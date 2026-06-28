"""
QuantLens — Unit Tests cho Order Book Engine
=============================================
Kiểm tra toàn diện logic đồng bộ của OrderBook:
  - apply_snapshot: bootstrap book từ REST response
  - apply_delta: update levels (thêm/xóa/sửa)
  - Gap detection: phát hiện sequence break → trigger resync
  - Buffer drain: đồng bộ buffer với snapshot
  - Book pruning: xóa levels xa để tiết kiệm memory
  - Edge cases: giá trị 0, empty book, float precision

Chạy:
    cd quantlens/backend
    pip install -r requirements.txt
    pytest tests/test_order_book.py -v
"""

from __future__ import annotations

import pytest
from decimal import Decimal

from app.core.order_book import OrderBook, SyncState, BookLevel


# ============================================================
# Fixtures — Dữ liệu mẫu
# ============================================================

@pytest.fixture
def fresh_book() -> OrderBook:
    """OrderBook mới hoàn toàn, chưa có snapshot."""
    return OrderBook(symbol="btcusdt")


@pytest.fixture
def snapshot_data() -> dict:
    """
    Giả lập REST snapshot từ Binance /api/v3/depth.
    BTC đang ở khoảng $65,000.
    """
    return {
        "lastUpdateId": 1000,
        "bids": [
            ["65000.00", "1.5"],    # Best bid
            ["64999.00", "2.3"],
            ["64998.00", "0.8"],
            ["64997.00", "5.0"],
            ["64996.00", "1.2"],
        ],
        "asks": [
            ["65001.00", "0.9"],    # Best ask
            ["65002.00", "3.1"],
            ["65003.00", "1.7"],
            ["65004.00", "0.5"],
            ["65005.00", "2.2"],
        ],
    }


@pytest.fixture
def synced_book(fresh_book: OrderBook, snapshot_data: dict) -> OrderBook:
    """OrderBook đã apply snapshot và drain buffer thành công."""
    fresh_book.apply_snapshot(snapshot_data)
    # Sau khi apply_snapshot với buffer rỗng, state phải là LIVE
    return fresh_book


def make_delta_event(
    U: int,
    u: int,
    bids: list[list[str]] | None = None,
    asks: list[list[str]] | None = None,
) -> dict:
    """Helper tạo delta event giống format Binance WebSocket."""
    return {
        "e": "depthUpdate",
        "E": 1700000000000,
        "s": "BTCUSDT",
        "U": U,
        "u": u,
        "b": bids or [],
        "a": asks or [],
    }


# ============================================================
# Test Suite 1: apply_snapshot
# ============================================================

class TestApplySnapshot:

    def test_initial_state_is_buffering(self, fresh_book: OrderBook):
        """Book mới phải ở trạng thái BUFFERING."""
        assert fresh_book.state == SyncState.BUFFERING

    def test_snapshot_populates_bids_and_asks(self, synced_book: OrderBook):
        """Sau snapshot, bids và asks phải có đúng số levels."""
        assert synced_book.bid_depth == 5
        assert synced_book.ask_depth == 5

    def test_state_transitions_to_live(self, synced_book: OrderBook):
        """Sau snapshot với buffer rỗng, state phải là LIVE."""
        assert synced_book.state == SyncState.LIVE
        assert synced_book.is_live is True

    def test_last_update_id_set_correctly(self, synced_book: OrderBook, snapshot_data: dict):
        """last_update_id phải bằng lastUpdateId từ snapshot."""
        assert synced_book.last_update_id == snapshot_data["lastUpdateId"]

    def test_best_bid_is_highest_price(self, synced_book: OrderBook):
        """Best bid phải là giá cao nhất trong bids."""
        best_bid = synced_book.best_bid()
        assert best_bid is not None
        assert best_bid.price == 65000.00

    def test_best_ask_is_lowest_price(self, synced_book: OrderBook):
        """Best ask phải là giá thấp nhất trong asks."""
        best_ask = synced_book.best_ask()
        assert best_ask is not None
        assert best_ask.price == 65001.00

    def test_bids_sorted_descending(self, synced_book: OrderBook):
        """Bids phải được sắp xếp giảm dần theo giá."""
        snapshot = synced_book.get_top_n(n=5)
        prices = [level.price for level in snapshot.bids]
        assert prices == sorted(prices, reverse=True)

    def test_asks_sorted_ascending(self, synced_book: OrderBook):
        """Asks phải được sắp xếp tăng dần theo giá."""
        snapshot = synced_book.get_top_n(n=5)
        prices = [level.price for level in snapshot.asks]
        assert prices == sorted(prices)

    def test_spread_calculation(self, synced_book: OrderBook):
        """Spread absolute phải = best_ask - best_bid = 1.0 USDT."""
        snapshot = synced_book.get_top_n()
        assert abs(snapshot.spread_abs - 1.0) < 1e-9

    def test_snapshot_clears_previous_data(self, synced_book: OrderBook, snapshot_data: dict):
        """Apply snapshot lần 2 phải xóa data cũ và load mới."""
        new_snapshot = {
            "lastUpdateId": 2000,
            "bids": [["70000.00", "1.0"]],
            "asks": [["70001.00", "1.0"]],
        }
        synced_book.apply_snapshot(new_snapshot)
        assert synced_book.bid_depth == 1
        assert synced_book.ask_depth == 1
        assert synced_book.best_bid().price == 70000.00


# ============================================================
# Test Suite 2: apply_delta — Normal Operations
# ============================================================

class TestApplyDeltaNormal:

    def test_update_existing_bid_level(self, synced_book: OrderBook):
        """Cập nhật qty của một bid level đã tồn tại."""
        event = make_delta_event(
            U=1001, u=1001,
            bids=[["65000.00", "9.9"]],   # Thay đổi qty của best bid
        )
        result = synced_book.apply_delta(event)
        assert result is True
        assert synced_book.best_bid().qty == pytest.approx(9.9, rel=1e-6)

    def test_add_new_bid_level(self, synced_book: OrderBook):
        """Thêm một bid level mới vào book."""
        initial_depth = synced_book.bid_depth
        event = make_delta_event(
            U=1001, u=1001,
            bids=[["64995.00", "7.5"]],   # Giá mới, chưa tồn tại
        )
        synced_book.apply_delta(event)
        assert synced_book.bid_depth == initial_depth + 1

    def test_delete_bid_level_with_zero_qty(self, synced_book: OrderBook):
        """
        qty = "0.00000000" nghĩa là xóa level đó khỏi book.
        Đây là Binance convention.
        """
        initial_depth = synced_book.bid_depth
        event = make_delta_event(
            U=1001, u=1001,
            bids=[["65000.00", "0.00000000"]],   # Xóa best bid
        )
        synced_book.apply_delta(event)
        assert synced_book.bid_depth == initial_depth - 1
        # Best bid bây giờ phải là 64999.00
        assert synced_book.best_bid().price == 64999.00

    def test_delete_nonexistent_level_is_safe(self, synced_book: OrderBook):
        """Xóa một level không tồn tại trong book phải không raise exception."""
        initial_depth = synced_book.bid_depth
        event = make_delta_event(
            U=1001, u=1001,
            bids=[["99999.00", "0"]],   # Level không tồn tại
        )
        result = synced_book.apply_delta(event)
        assert result is True
        assert synced_book.bid_depth == initial_depth  # Depth không thay đổi

    def test_stale_event_is_dropped(self, synced_book: OrderBook):
        """Event có u <= last_update_id phải bị bỏ qua (không apply)."""
        old_best_bid_qty = synced_book.best_bid().qty
        stale_event = make_delta_event(
            U=500, u=999,   # u=999 < last_update_id=1000 → stale
            bids=[["65000.00", "0"]],   # Nếu apply sẽ xóa best bid
        )
        result = synced_book.apply_delta(stale_event)
        assert result is True  # Không trả về error, chỉ drop silently
        # Best bid phải VẪN tồn tại (event không được apply)
        assert synced_book.best_bid() is not None
        assert synced_book.best_bid().qty == pytest.approx(old_best_bid_qty)

    def test_sequential_events_update_correctly(self, synced_book: OrderBook):
        """Nhiều events liên tiếp phải apply đúng thứ tự."""
        # Event 1: cập nhật best bid
        synced_book.apply_delta(make_delta_event(U=1001, u=1001, bids=[["65000.00", "5.0"]]))
        # Event 2: xóa best bid
        synced_book.apply_delta(make_delta_event(U=1002, u=1002, bids=[["65000.00", "0"]]))
        # Event 3: thêm ask mới
        synced_book.apply_delta(make_delta_event(U=1003, u=1003, asks=[["65000.50", "3.0"]]))

        assert synced_book.last_update_id == 1003
        assert synced_book.best_ask().price == 65000.50


# ============================================================
# Test Suite 3: Gap Detection & Resync
# ============================================================

class TestGapDetection:

    def test_gap_returns_false(self, synced_book: OrderBook):
        """
        ★ QUAN TRỌNG: Gap trong sequence phải trả về False
        để caller trigger resync.
        """
        # lastUpdateId=1000, next expected U=1001
        # Nhưng event có U=1005 → GAP!
        gap_event = make_delta_event(U=1005, u=1010)
        result = synced_book.apply_delta(gap_event)
        assert result is False

    def test_gap_changes_state_to_resyncing(self, synced_book: OrderBook):
        """Sau khi phát hiện gap, state phải chuyển sang RESYNCING."""
        gap_event = make_delta_event(U=1005, u=1010)
        synced_book.apply_delta(gap_event)
        assert synced_book.state == SyncState.RESYNCING
        assert synced_book.needs_resync() is True

    def test_events_during_resync_are_buffered(self, synced_book: OrderBook):
        """Events nhận được khi đang RESYNCING phải được buffer, không apply."""
        # Trigger gap
        synced_book.apply_delta(make_delta_event(U=1005, u=1010))
        assert synced_book.state == SyncState.RESYNCING

        # Nhận thêm event trong khi resync
        initial_update_id = synced_book.last_update_id
        synced_book.apply_delta(make_delta_event(U=1011, u=1015))
        # last_update_id phải không thay đổi (event bị buffer, không apply)
        assert synced_book.last_update_id == initial_update_id

    def test_reset_for_resync_clears_book(self, synced_book: OrderBook):
        """reset_for_resync() phải xóa toàn bộ book và buffer."""
        synced_book.apply_delta(make_delta_event(U=1005, u=1010))  # Trigger gap
        synced_book.reset_for_resync()

        assert synced_book.bid_depth == 0
        assert synced_book.ask_depth == 0
        assert synced_book.state == SyncState.BUFFERING

    def test_full_resync_cycle(self, fresh_book: OrderBook, snapshot_data: dict):
        """
        ★ INTEGRATION TEST: Toàn bộ chu kỳ gap → resync → live.
        """
        # Bước 1: Initial sync
        fresh_book.apply_snapshot(snapshot_data)
        assert fresh_book.state == SyncState.LIVE

        # Bước 2: Normal delta
        fresh_book.apply_delta(make_delta_event(U=1001, u=1001))
        assert fresh_book.state == SyncState.LIVE

        # Bước 3: Gap detected
        result = fresh_book.apply_delta(make_delta_event(U=1010, u=1010))
        assert result is False
        assert fresh_book.state == SyncState.RESYNCING

        # Bước 4: Reset cho resync
        fresh_book.reset_for_resync()
        assert fresh_book.state == SyncState.BUFFERING

        # Bước 5: Buffer events trong khi chờ snapshot mới
        fresh_book.apply_delta(make_delta_event(U=1010, u=1010, asks=[["65001.00", "2.0"]]))
        assert fresh_book.state == SyncState.BUFFERING

        # Bước 6: Snapshot mới về
        new_snapshot = {
            "lastUpdateId": 1009,  # snapshot_id = 1009
            "bids": [["65000.00", "1.0"]],
            "asks": [["65001.00", "1.0"]],
        }
        fresh_book.apply_snapshot(new_snapshot)

        # Bước 7: Sau khi drain buffer, event U=1010 hợp lệ (U <= snap_id+1 <= u)
        # 1010 <= 1010 <= 1010 → TRUE → state = LIVE
        assert fresh_book.state == SyncState.LIVE
        assert fresh_book.last_update_id == 1010
        # Best ask phải được update bởi buffered event
        assert fresh_book.best_ask().qty == pytest.approx(2.0, rel=1e-6)


# ============================================================
# Test Suite 4: Buffering Before Snapshot
# ============================================================

class TestBufferingLogic:

    def test_events_before_snapshot_are_buffered(self, fresh_book: OrderBook):
        """Events nhận trước snapshot phải được buffer, không apply."""
        event = make_delta_event(U=1001, u=1001, bids=[["65000.00", "1.0"]])
        result = fresh_book.apply_delta(event)
        # Return True (buffered successfully, không phải lỗi)
        assert result is True
        # Book vẫn rỗng vì chưa có snapshot
        assert fresh_book.bid_depth == 0
        assert fresh_book.state == SyncState.BUFFERING

    def test_valid_buffered_event_applied_after_snapshot(
        self, fresh_book: OrderBook, snapshot_data: dict
    ):
        """
        Event buffer trước snapshot phải được apply sau khi snapshot về.
        Điều kiện hợp lệ: U <= snap_id + 1 <= u
        """
        # Buffer event trước snapshot
        # snap_id sẽ là 1000, event này có U=1000, u=1001
        # → 1000 <= 1001 <= 1001 → HỢP LỆ
        fresh_book.apply_delta(make_delta_event(
            U=1000, u=1001,
            asks=[["65001.00", "99.9"]]  # Update best ask qty
        ))
        assert fresh_book.state == SyncState.BUFFERING

        # Apply snapshot
        fresh_book.apply_snapshot(snapshot_data)  # lastUpdateId=1000

        # State phải là LIVE và event đã được apply
        assert fresh_book.state == SyncState.LIVE
        assert fresh_book.best_ask().qty == pytest.approx(99.9, rel=1e-6)

    def test_stale_buffered_events_are_dropped(
        self, fresh_book: OrderBook, snapshot_data: dict
    ):
        """
        Buffered events có u <= snap_id phải bị drop khi drain.
        """
        # Buffer event cũ hơn snapshot
        fresh_book.apply_delta(make_delta_event(
            U=500, u=800,   # u=800 < snap_id=1000 → stale
            bids=[["65000.00", "0"]]  # Nếu apply sẽ xóa best bid
        ))

        # Apply snapshot
        fresh_book.apply_snapshot(snapshot_data)

        # Book phải còn đầy đủ 5 bids (stale event không được apply)
        assert fresh_book.bid_depth == 5
        assert fresh_book.state == SyncState.LIVE


# ============================================================
# Test Suite 5: Book Pruning
# ============================================================

class TestBookPruning:

    def test_prune_removes_excess_levels(self, fresh_book: OrderBook):
        """prune() phải xóa các levels vượt quá max_levels."""
        # Tạo snapshot với 10 levels mỗi phía
        large_snapshot = {
            "lastUpdateId": 1000,
            "bids": [[str(65000 - i), "1.0"] for i in range(10)],
            "asks": [[str(65001 + i), "1.0"] for i in range(10)],
        }
        fresh_book.apply_snapshot(large_snapshot)
        assert fresh_book.bid_depth == 10
        assert fresh_book.ask_depth == 10

        # Prune xuống còn 5
        removed = fresh_book.prune(max_levels=5)

        assert removed == 10  # 5 bid + 5 ask bị xóa
        assert fresh_book.bid_depth == 5
        assert fresh_book.ask_depth == 5

    def test_prune_keeps_best_levels(self, fresh_book: OrderBook):
        """
        Sau khi prune, các levels giữ lại phải là các levels TỐT NHẤT
        (gần mid price nhất), không phải các levels xa.
        """
        large_snapshot = {
            "lastUpdateId": 1000,
            "bids": [[str(65000 - i), "1.0"] for i in range(10)],
            "asks": [[str(65001 + i), "1.0"] for i in range(10)],
        }
        fresh_book.apply_snapshot(large_snapshot)
        fresh_book.prune(max_levels=3)

        snapshot = fresh_book.get_top_n(n=3)
        bid_prices = [l.price for l in snapshot.bids]
        ask_prices = [l.price for l in snapshot.asks]

        # Bids: giữ 65000, 64999, 64998 (không phải 64992, 64991...)
        assert bid_prices == [65000.0, 64999.0, 64998.0]
        # Asks: giữ 65001, 65002, 65003 (không phải 65008, 65009...)
        assert ask_prices == [65001.0, 65002.0, 65003.0]

    def test_prune_on_book_within_limit_does_nothing(self, synced_book: OrderBook):
        """Prune trên book đã có ít hơn max_levels phải không xóa gì."""
        assert synced_book.bid_depth == 5  # Đã ít hơn 100
        removed = synced_book.prune(max_levels=100)
        assert removed == 0
        assert synced_book.bid_depth == 5

    def test_prune_empty_book_is_safe(self, fresh_book: OrderBook):
        """Prune trên book rỗng phải không raise exception."""
        removed = fresh_book.prune(max_levels=10)
        assert removed == 0


# ============================================================
# Test Suite 6: get_top_n & Diagnostics
# ============================================================

class TestBookSnapshot:

    def test_get_top_n_limits_output(self, synced_book: OrderBook):
        """get_top_n(n=2) phải trả về tối đa 2 levels mỗi phía."""
        snapshot = synced_book.get_top_n(n=2)
        assert len(snapshot.bids) == 2
        assert len(snapshot.asks) == 2

    def test_mid_price_is_average_of_best(self, synced_book: OrderBook):
        """Mid price = (best_bid + best_ask) / 2."""
        snapshot = synced_book.get_top_n()
        expected_mid = (65000.0 + 65001.0) / 2.0  # = 65000.5
        assert snapshot.mid_price == pytest.approx(expected_mid, rel=1e-9)

    def test_is_synced_reflects_state(self, fresh_book: OrderBook, snapshot_data: dict):
        """is_synced phải False trước snapshot, True sau."""
        snap_before = fresh_book.get_top_n()
        assert snap_before.is_synced is False

        fresh_book.apply_snapshot(snapshot_data)
        snap_after = fresh_book.get_top_n()
        assert snap_after.is_synced is True

    def test_diagnostics_returns_correct_info(self, synced_book: OrderBook):
        """diagnostics() phải trả về dict với đầy đủ thông tin."""
        diag = synced_book.diagnostics()
        assert diag["symbol"] == "btcusdt"
        assert diag["state"] == "LIVE"
        assert diag["bid_levels"] == 5
        assert diag["ask_levels"] == 5
        assert diag["gap_count"] == 0
