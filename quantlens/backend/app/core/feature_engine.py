"""
QuantLens — Real-time Feature Engine
======================================
Tính toán liên tục các chỉ số vi mô thị trường từ Order Book L2.

CÁC CHỈ SỐ (kế thừa từ Optiver book_features.py):
  WAP   = (bid_p × ask_q + ask_p × bid_q) / (bid_q + ask_q)
  spread_rel = (ask₁ - bid₁) / mid_price
  imbalance  = (Σbid_q - Σask_q) / (Σbid_q + Σask_q)  ∈ [-1, +1]
  log_return = ln(WAP_t / WAP_{t-1})
  RV         = √(Σ r_t²)  — rolling 600 ticks (10 phút)
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from loguru import logger

from app.config import settings

if TYPE_CHECKING:
    from app.core.order_book import OrderBook


@dataclass
class FeatureSnapshot:
    """Bộ chỉ số vi mô tại một thời điểm — được serialize bằng orjson."""
    symbol: str
    timestamp_ms: int
    tick_count: int
    wap: float
    bid_price1: float
    ask_price1: float
    mid_price: float
    spread_rel: float        # Relative spread
    spread_abs: float        # Absolute spread (USDT)
    volume_imbalance: float  # [-1.0, +1.0]
    total_bid_volume: float
    total_ask_volume: float
    log_return: float
    realized_volatility: float
    rv_window_size: int
    book_is_live: bool
    bid_levels: int
    ask_levels: int

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "timestamp_ms": self.timestamp_ms,
            "tick_count": self.tick_count,
            "wap": self.wap,
            "bid_price1": self.bid_price1,
            "ask_price1": self.ask_price1,
            "mid_price": self.mid_price,
            "spread_rel": self.spread_rel,
            "spread_abs": self.spread_abs,
            "volume_imbalance": self.volume_imbalance,
            "total_bid_volume": self.total_bid_volume,
            "total_ask_volume": self.total_ask_volume,
            "log_return": self.log_return,
            "realized_volatility": self.realized_volatility,
            "rv_window_size": self.rv_window_size,
            "book_is_live": self.book_is_live,
            "bid_levels": self.bid_levels,
            "ask_levels": self.ask_levels,
        }


class FeatureEngine:
    """
    Stateful real-time feature computation engine.
    Không thread-safe — thiết kế cho single asyncio event loop.
    """

    def __init__(self, order_book: "OrderBook") -> None:
        self._book = order_book
        self._symbol = order_book.symbol
        self._tick_count: int = 0
        # Rolling WAP: maxlen=600 → 10 phút @ 1 tick/s (khớp Optiver)
        self._wap_history: deque[float] = deque(maxlen=settings.RV_WINDOW_SIZE)
        self._prev_wap: float | None = None
        self._last_snapshot: FeatureSnapshot | None = None
        logger.info(
            f"[FeatureEngine:{self._symbol.upper()}] Initialized. "
            f"RV window={settings.RV_WINDOW_SIZE} ticks, "
            f"ImbalanceLevels={settings.FEATURE_TOP_N_LEVELS}"
        )

    def compute(self) -> FeatureSnapshot | None:
        """
        Tính toàn bộ feature set. Gọi mỗi FEATURE_TICK_INTERVAL_S giây.
        Returns None nếu OrderBook chưa có đủ dữ liệu.
        """
        best_bid = self._book.best_bid()
        best_ask = self._book.best_ask()
        if best_bid is None or best_ask is None:
            return None

        self._tick_count += 1
        now_ms = int(time.time() * 1000)

        # 1. WAP — cross-weighted average price
        wap = _compute_wap(best_bid.price, best_bid.qty, best_ask.price, best_ask.qty)

        # 2. Spread
        mid_price = (best_bid.price + best_ask.price) / 2.0
        spread_abs = best_ask.price - best_bid.price
        spread_rel = spread_abs / mid_price if mid_price > 0 else 0.0

        # 3. Volume Imbalance (top N levels)
        top_n = settings.FEATURE_TOP_N_LEVELS
        book_snap = self._book.get_top_n(n=top_n)
        total_bid_vol = sum(lv.qty for lv in book_snap.bids)
        total_ask_vol = sum(lv.qty for lv in book_snap.asks)
        total_vol = total_bid_vol + total_ask_vol
        volume_imbalance = (total_bid_vol - total_ask_vol) / total_vol if total_vol > 0 else 0.0

        # 4. Log Return
        log_return = 0.0
        if self._prev_wap is not None and self._prev_wap > 0 and wap > 0:
            log_return = math.log(wap / self._prev_wap)

        # 5. Update rolling history
        self._wap_history.append(wap)
        self._prev_wap = wap

        # 6. Realized Volatility (rolling)
        rv, rv_window = _compute_realized_volatility(self._wap_history)

        # 7. Piggy-back: trigger pruning on the 1s tick
        pruned = self._book.prune_if_needed()
        if pruned > 0:
            logger.debug(f"[FeatureEngine:{self._symbol.upper()}] Pruned {pruned} stale levels.")

        snapshot = FeatureSnapshot(
            symbol=self._symbol, timestamp_ms=now_ms, tick_count=self._tick_count,
            wap=wap, bid_price1=best_bid.price, ask_price1=best_ask.price,
            mid_price=mid_price, spread_rel=spread_rel, spread_abs=spread_abs,
            volume_imbalance=volume_imbalance,
            total_bid_volume=total_bid_vol, total_ask_volume=total_ask_vol,
            log_return=log_return, realized_volatility=rv, rv_window_size=rv_window,
            book_is_live=self._book.is_live,
            bid_levels=self._book.bid_depth, ask_levels=self._book.ask_depth,
        )
        self._last_snapshot = snapshot

        logger.debug(
            f"[FeatureEngine:{self._symbol.upper()}] Tick #{self._tick_count}: "
            f"WAP={wap:.2f}, Spread={spread_rel*100:.4f}%, "
            f"Imbalance={volume_imbalance:+.4f}, RV={rv:.6f} ({rv_window}tks)"
        )
        return snapshot

    @property
    def last_snapshot(self) -> FeatureSnapshot | None:
        return self._last_snapshot

    @property
    def tick_count(self) -> int:
        return self._tick_count


def _compute_wap(bid_p: float, bid_q: float, ask_p: float, ask_q: float) -> float:
    """WAP = (bid_p × ask_q + ask_p × bid_q) / (bid_q + ask_q)."""
    denom = bid_q + ask_q
    if denom == 0:
        return (bid_p + ask_p) / 2.0
    return (bid_p * ask_q + ask_p * bid_q) / denom


def _compute_realized_volatility(wap_history: deque[float]) -> tuple[float, int]:
    """
    RV = √(Σ r_t²) với r_t = ln(WAP_t / WAP_{t-1}).
    Vectorized bằng numpy. Trả về (rv, n_ticks_in_window).
    """
    n = len(wap_history)
    if n < 2:
        return 0.0, n
    prices = np.fromiter(wap_history, dtype=np.float64, count=n)
    log_returns = np.diff(np.log(prices))
    valid = log_returns[np.isfinite(log_returns)]
    if len(valid) == 0:
        return 0.0, n
    return float(np.sqrt(np.sum(valid ** 2))), len(valid) + 1
