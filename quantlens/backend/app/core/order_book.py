"""
QuantLens — Order Book Engine
==============================
Module cốt lõi chịu trách nhiệm tái tạo và duy trì Order Book L2 chính xác
từ Binance WebSocket stream.

THUẬT TOÁN ĐỒNG BỘ (Binance Official — Managed Order Book):
════════════════════════════════════════════════════════════
Bước 1: Mở kết nối WebSocket → bắt đầu BUFFER tất cả event nhận được.
Bước 2: Fetch REST Snapshot qua HTTP → nhận lastUpdateId (gọi là U_snap).
Bước 3: Drop tất cả event trong buffer có: event['u'] <= U_snap (quá cũ).
Bước 4: Event đầu tiên hợp lệ PHẢI thỏa: event['U'] <= U_snap + 1 <= event['u'].
         Nếu không thỏa → restart từ Bước 2.
Bước 5: Từ đó, apply từng event theo thứ tự. Mỗi event phải có:
         event['U'] == previous_event['u'] + 1
         Nếu có gap → restart từ Bước 2 (Resync).
Bước 6: Định kỳ chạy prune() để xóa levels quá xa, tránh memory leak.

KIẾN TRÚC DỮ LIỆU:
═══════════════════
- Bid side: SortedDict với key = -Decimal(price) → tự động sort descending.
- Ask side: SortedDict với key = +Decimal(price) → tự động sort ascending.
- Dùng Decimal (không phải float) cho price key vì float gây sai lệch precision
  dẫn đến lỗi key lookup (ví dụ: 0.1 + 0.2 ≠ 0.3 trong float).

Tham khảo: https://binance-docs.github.io/apidocs/spot/en/#how-to-manage-a-local-order-book-correctly
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import Enum, auto
from typing import NamedTuple

from loguru import logger
from sortedcontainers import SortedDict

from app.config import settings


# ============================================================
# Data Types
# ============================================================

class SyncState(Enum):
    """Trạng thái đồng bộ của Order Book."""
    BUFFERING   = auto()  # Chờ snapshot: đang buffer WS events
    SYNCING     = auto()  # Đang drain buffer sau khi có snapshot
    LIVE        = auto()  # Đã đồng bộ, đang apply delta real-time
    RESYNCING   = auto()  # Phát hiện gap, đang chờ snapshot mới


class BookLevel(NamedTuple):
    """Một mức giá trong Order Book."""
    price: float
    qty: float

    def __repr__(self) -> str:
        return f"BookLevel(price={self.price:.2f}, qty={self.qty:.6f})"


@dataclass
class BookSnapshot:
    """
    Snapshot đầy đủ của Order Book tại một thời điểm.
    Được gửi qua Redis và WebSocket xuống Frontend.
    """
    symbol: str
    timestamp_ms: int           # Unix timestamp (milliseconds)
    last_update_id: int
    bids: list[BookLevel]       # Top N bids, sorted price descending
    asks: list[BookLevel]       # Top N asks, sorted price ascending
    mid_price: float            # (best_bid + best_ask) / 2
    spread: float               # (best_ask - best_bid) / mid_price (relative spread)
    spread_abs: float           # best_ask - best_bid (absolute spread in USDT)
    is_synced: bool


# ============================================================
# Core Order Book Engine
# ============================================================

class OrderBook:
    """
    Order Book L2 Engine cho một trading pair (symbol).

    Thread-safety: Class này KHÔNG thread-safe. Thiết kế để chạy
    trong single asyncio event loop. Gọi tất cả methods từ cùng
    một coroutine context.
    """

    def __init__(self, symbol: str) -> None:
        self.symbol: str = symbol.lower()

        # ── Bid/Ask Storage ──────────────────────────────────────────
        # TRICK: Bid dùng key âm (-price) để SortedDict (ascending by default)
        # tự động sắp xếp bid theo thứ tự descending khi iterate.
        # → bids.keys()[0] = -best_bid_price (giá trị âm nhỏ nhất = giá cao nhất)
        self._bids: SortedDict = SortedDict()  # key = -Decimal(price)
        self._asks: SortedDict = SortedDict()  # key = +Decimal(price)

        # ── Sync State Machine ───────────────────────────────────────
        self._state: SyncState = SyncState.BUFFERING
        self._last_update_id: int = 0
        self._prev_final_update_id: int = 0  # 'u' của event trước đó

        # Buffer lưu WS events trong khi chờ REST snapshot
        # maxlen tránh memory blow-up nếu snapshot quá chậm
        self._event_buffer: deque[dict] = deque(maxlen=500)

        # ── Metrics / Monitoring ─────────────────────────────────────
        self._total_updates: int = 0
        self._gap_count: int = 0
        self._last_prune_ts: float = time.monotonic()

        logger.info(
            f"[OrderBook:{self.symbol.upper()}] Initialized. "
            f"State={self._state.name}, MaxLevels={settings.BOOK_MAX_LEVELS}"
        )

    # ================================================================
    # Public API — State Transitions
    # ================================================================

    def apply_snapshot(self, snapshot: dict) -> None:
        """
        Áp dụng REST snapshot để bootstrap Order Book.

        Được gọi MỘT LẦN khi khởi động, hoặc sau khi resync.

        Args:
            snapshot: Response JSON từ GET /api/v3/depth endpoint.
                      Cấu trúc: {
                          "lastUpdateId": int,
                          "bids": [["price_str", "qty_str"], ...],
                          "asks": [["price_str", "qty_str"], ...]
                      }
        """
        snap_id = snapshot.get("lastUpdateId", 0)
        logger.info(
            f"[OrderBook:{self.symbol.upper()}] Applying snapshot. "
            f"lastUpdateId={snap_id}, "
            f"bids={len(snapshot.get('bids', []))}, "
            f"asks={len(snapshot.get('asks', []))}"
        )

        # Clear toàn bộ book hiện tại
        self._bids.clear()
        self._asks.clear()

        # Load bids từ snapshot
        for price_str, qty_str in snapshot.get("bids", []):
            self._set_level(self._bids, price_str, qty_str, side="bid")

        # Load asks từ snapshot
        for price_str, qty_str in snapshot.get("asks", []):
            self._set_level(self._asks, price_str, qty_str, side="ask")

        self._last_update_id = snap_id
        self._prev_final_update_id = snap_id
        self._state = SyncState.SYNCING

        # Drain buffer: apply các event đã buffer được trước khi snapshot về
        self._drain_buffer()

        logger.success(
            f"[OrderBook:{self.symbol.upper()}] Snapshot applied. "
            f"State={self._state.name}, BidLevels={len(self._bids)}, AskLevels={len(self._asks)}"
        )

    def apply_delta(self, event: dict) -> bool:
        """
        Áp dụng một delta event từ WebSocket depth stream.

        Args:
            event: WS message đã parse. Cấu trúc Binance:
                   {
                       "e": "depthUpdate",
                       "E": timestamp_ms,
                       "s": "BTCUSDT",
                       "U": first_update_id_in_event,   ← U (uppercase)
                       "u": final_update_id_in_event,   ← u (lowercase)
                       "b": [["price", "qty"], ...],    ← bid changes
                       "a": [["price", "qty"], ...]     ← ask changes
                   }

        Returns:
            True  → apply thành công.
            False → phát hiện gap, caller phải trigger resync.
        """
        # ── Phase: BUFFERING ──────────────────────────────────────────
        # Chưa có snapshot → buffer event, chưa apply
        if self._state == SyncState.BUFFERING:
            self._event_buffer.append(event)
            return True

        # ── Phase: RESYNCING ─────────────────────────────────────────
        # Đang chờ snapshot mới sau khi phát hiện gap → buffer tiếp
        if self._state == SyncState.RESYNCING:
            self._event_buffer.append(event)
            return True

        # ── Phase: LIVE — Kiểm tra sequence continuity ────────────────
        U = event.get("U", 0)  # first_update_id_in_event
        u = event.get("u", 0)  # final_update_id_in_event

        # Drop event quá cũ (đã bao gồm trong snapshot)
        if u <= self._last_update_id:
            logger.debug(
                f"[OrderBook:{self.symbol.upper()}] Dropping stale event "
                f"u={u} <= last_update_id={self._last_update_id}"
            )
            return True

        # Kiểm tra gap: expected U = prev_u + 1
        expected_U = self._last_update_id + 1
        if U > expected_U:
            self._gap_count += 1
            logger.warning(
                f"[OrderBook:{self.symbol.upper()}] ⚠ GAP DETECTED! "
                f"Expected U={expected_U}, got U={U}. "
                f"Gap count={self._gap_count}. Triggering resync."
            )
            # Buffer event này vào để không mất khi resync
            self._event_buffer.append(event)
            self._state = SyncState.RESYNCING
            return False  # Signal caller to trigger resync

        # ── Apply delta ────────────────────────────────────────────────
        self._apply_levels(event.get("b", []), self._bids, side="bid")
        self._apply_levels(event.get("a", []), self._asks, side="ask")

        self._prev_final_update_id = self._last_update_id
        self._last_update_id = u
        self._total_updates += 1

        return True

    def needs_resync(self) -> bool:
        """Kiểm tra xem book có cần fetch snapshot mới không."""
        return self._state == SyncState.RESYNCING

    def reset_for_resync(self) -> None:
        """
        Reset trạng thái để chuẩn bị nhận snapshot mới.
        Gọi trước khi fetch REST snapshot sau khi phát hiện gap.
        """
        logger.info(
            f"[OrderBook:{self.symbol.upper()}] Resetting for resync. "
            f"Clearing book and buffer."
        )
        self._bids.clear()
        self._asks.clear()
        self._event_buffer.clear()
        self._state = SyncState.BUFFERING
        self._last_update_id = 0

    # ================================================================
    # Public API — Data Access
    # ================================================================

    def get_top_n(self, n: int | None = None) -> BookSnapshot:
        """
        Lấy top N bid/ask levels cùng các metrics cơ bản.

        Args:
            n: Số levels muốn lấy. Mặc định dùng FEATURE_TOP_N_LEVELS trong config.

        Returns:
            BookSnapshot với đầy đủ thông tin để gửi lên Redis/WebSocket.
        """
        if n is None:
            n = settings.FEATURE_TOP_N_LEVELS

        # Lấy top N bids: key âm nên giá trị đầu tiên = best bid
        bids = [
            BookLevel(price=float(-k), qty=float(v))
            for k, v in list(self._bids.items())[:n]
        ]
        asks = [
            BookLevel(price=float(k), qty=float(v))
            for k, v in list(self._asks.items())[:n]
        ]

        # Tính toán mid price và spread
        best_bid_price = bids[0].price if bids else 0.0
        best_ask_price = asks[0].price if asks else 0.0
        mid_price = (best_bid_price + best_ask_price) / 2.0 if bids and asks else 0.0
        spread_abs = best_ask_price - best_bid_price
        spread_rel = spread_abs / mid_price if mid_price > 0 else 0.0

        return BookSnapshot(
            symbol=self.symbol,
            timestamp_ms=int(time.time() * 1000),
            last_update_id=self._last_update_id,
            bids=bids,
            asks=asks,
            mid_price=mid_price,
            spread=spread_rel,
            spread_abs=spread_abs,
            is_synced=self._state == SyncState.LIVE,
        )

    def best_bid(self) -> BookLevel | None:
        """Trả về best bid level (giá cao nhất phía mua)."""
        if not self._bids:
            return None
        key, qty = self._bids.peekitem(0)  # peekitem(0) = first key (âm nhỏ nhất = giá cao nhất)
        return BookLevel(price=float(-key), qty=float(qty))

    def best_ask(self) -> BookLevel | None:
        """Trả về best ask level (giá thấp nhất phía bán)."""
        if not self._asks:
            return None
        key, qty = self._asks.peekitem(0)  # peekitem(0) = first key (dương nhỏ nhất = giá thấp nhất)
        return BookLevel(price=float(key), qty=float(qty))

    # ================================================================
    # Book Pruning — Chống Memory Leak
    # ================================================================

    def prune_if_needed(self) -> int:
        """
        Kiểm tra xem đã đến lúc prune chưa (dựa vào BOOK_PRUNING_INTERVAL_S).
        Nếu đủ điều kiện, gọi prune() và trả về số levels đã xóa.

        Thiết kế gọi từ Feature Engine tick mỗi giây → overhead rất thấp.
        """
        now = time.monotonic()
        elapsed = now - self._last_prune_ts
        if elapsed >= settings.BOOK_PRUNING_INTERVAL_S:
            removed = self.prune(max_levels=settings.BOOK_MAX_LEVELS)
            self._last_prune_ts = now
            return removed
        return 0

    def prune(self, max_levels: int | None = None) -> int:
        """
        Xóa các levels vượt ngoài top N bid/ask để giới hạn memory.

        Ví dụ: BTC đang ở $65,000. Lệnh đặt ở $30,000 hay $100,000
        sẽ không bao giờ được fill trong ngắn hạn → an toàn để xóa khỏi RAM.

        Args:
            max_levels: Số levels tối đa giữ lại mỗi phía.
                        Mặc định dùng BOOK_MAX_LEVELS từ config.

        Returns:
            Tổng số levels đã xóa (bid + ask).
        """
        if max_levels is None:
            max_levels = settings.BOOK_MAX_LEVELS

        bid_before = len(self._bids)
        ask_before = len(self._asks)

        # Xóa bids thừa: chỉ giữ top max_levels
        # SortedDict với key âm → index 0 là best bid, index -1 là worst bid
        while len(self._bids) > max_levels:
            self._bids.popitem(-1)  # Xóa phần tử cuối = giá bid thấp nhất (xa nhất)

        # Xóa asks thừa: chỉ giữ top max_levels
        # SortedDict với key dương → index 0 là best ask, index -1 là worst ask
        while len(self._asks) > max_levels:
            self._asks.popitem(-1)  # Xóa phần tử cuối = giá ask cao nhất (xa nhất)

        removed = (bid_before - len(self._bids)) + (ask_before - len(self._asks))
        if removed > 0:
            logger.debug(
                f"[OrderBook:{self.symbol.upper()}] Pruned {removed} levels. "
                f"Bids: {bid_before}→{len(self._bids)}, "
                f"Asks: {ask_before}→{len(self._asks)}"
            )
        return removed

    # ================================================================
    # Properties / Diagnostics
    # ================================================================

    @property
    def state(self) -> SyncState:
        return self._state

    @property
    def last_update_id(self) -> int:
        return self._last_update_id

    @property
    def is_live(self) -> bool:
        """True nếu book đang ở trạng thái LIVE (đã sync, đang nhận delta)."""
        return self._state == SyncState.LIVE

    @property
    def bid_depth(self) -> int:
        """Số levels phía bid."""
        return len(self._bids)

    @property
    def ask_depth(self) -> int:
        """Số levels phía ask."""
        return len(self._asks)

    def diagnostics(self) -> dict:
        """Trả về thông tin debug của Order Book."""
        return {
            "symbol": self.symbol,
            "state": self._state.name,
            "last_update_id": self._last_update_id,
            "bid_levels": len(self._bids),
            "ask_levels": len(self._asks),
            "buffer_size": len(self._event_buffer),
            "total_updates": self._total_updates,
            "gap_count": self._gap_count,
        }

    # ================================================================
    # Private Helpers
    # ================================================================

    def _set_level(self, book_side: SortedDict, price_str: str, qty_str: str, side: str) -> None:
        """
        Thêm hoặc xóa một level vào book side.

        Binance convention: qty = "0.00000000" nghĩa là xóa level đó.
        """
        try:
            price = Decimal(price_str)
            qty = float(qty_str)
        except (InvalidOperation, ValueError) as e:
            logger.warning(f"Invalid price/qty: price={price_str!r}, qty={qty_str!r}. Error: {e}")
            return

        key = -price if side == "bid" else price

        if qty == 0.0:
            # Xóa level khỏi book
            book_side.pop(key, None)
        else:
            book_side[key] = qty

    def _apply_levels(self, levels: list[list[str]], book_side: SortedDict, side: str) -> None:
        """Apply danh sách thay đổi [price, qty] lên một phía của book."""
        for price_str, qty_str in levels:
            self._set_level(book_side, price_str, qty_str, side=side)

    def _drain_buffer(self) -> None:
        """
        Áp dụng các events đã buffer sau khi snapshot về.

        Logic theo spec Binance:
        1. Drop events có u <= lastUpdateId (quá cũ).
        2. Event đầu tiên hợp lệ PHẢI thỏa: U <= lastUpdateId + 1 <= u.
        3. Nếu không có event nào thỏa → state = LIVE (buffer trống / tất cả cũ).
        """
        snap_id = self._last_update_id
        applied_count = 0
        first_valid_found = False

        logger.debug(
            f"[OrderBook:{self.symbol.upper()}] Draining buffer. "
            f"Buffer size={len(self._event_buffer)}, snap_id={snap_id}"
        )

        while self._event_buffer:
            event = self._event_buffer.popleft()
            U = event.get("U", 0)
            u = event.get("u", 0)

            # Drop event cũ hơn snapshot
            if u <= snap_id:
                logger.debug(f"[Drain] Dropping stale event u={u}")
                continue

            # Kiểm tra event đầu tiên hợp lệ
            if not first_valid_found:
                if not (U <= snap_id + 1 <= u):
                    # Event không liên tiếp với snapshot → cần resync lại
                    logger.error(
                        f"[OrderBook:{self.symbol.upper()}] First buffered event "
                        f"not contiguous: U={U}, snap_id+1={snap_id+1}, u={u}. "
                        f"Will resync."
                    )
                    self._state = SyncState.RESYNCING
                    return
                first_valid_found = True

            # Apply delta
            self._apply_levels(event.get("b", []), self._bids, side="bid")
            self._apply_levels(event.get("a", []), self._asks, side="ask")
            self._last_update_id = u
            applied_count += 1

        # Hoàn thành drain → chuyển sang LIVE
        self._state = SyncState.LIVE
        logger.info(
            f"[OrderBook:{self.symbol.upper()}] Buffer drained. "
            f"Applied {applied_count} buffered events. State={self._state.name}"
        )
