from dataclasses import dataclass, field
from collections import deque
from typing import Dict, Any, List
import time

@dataclass
class Trade:
    timestamp: float
    action: str
    price: float
    qty: float

@dataclass
class BotState:
    cash: float = 100_000.0     # USD
    inventory: float = 0.0      # Số lượng BTC
    realized_pnl: float = 0.0   # USD
    trade_count: int = 0
    log: deque = field(default_factory=lambda: deque(maxlen=10))
    recent_trades: deque = field(default_factory=lambda: deque(maxlen=20))
    current_bid_price: float = 0.0
    current_ask_price: float = 0.0

    def equity(self, current_wap: float) -> float:
        """Tổng tài sản (Tiền mặt + Giá trị hàng tồn kho quy đổi theo WAP hiện tại)"""
        return self.cash + (self.inventory * current_wap)

class BaselineBot:
    """Bot giao dịch cố định Spread (0.005%), không phòng vệ rủi ro."""
    def __init__(self):
        self.state = BotState()
        self.half_spread = 0.00005
        self.max_inventory = 0.5
        self.qty = 0.01
        self.name = "Baseline"

    def update(self, wap: float, best_bid: float, best_ask: float, risk_score: float) -> None:
        p_ask = wap * (1 + self.half_spread)
        p_bid = wap * (1 - self.half_spread)
        
        self.state.current_ask_price = p_ask
        self.state.current_bid_price = p_bid

        # Mô phỏng khớp lệnh: Nếu giá Bid thực tế >= giá Ask của Bot -> Bot Bán được
        if best_bid >= p_ask:
            # Ràng buộc tồn kho: Nếu bán làm inventory < -max_inventory thì cấm
            if self.state.inventory - self.qty >= -self.max_inventory:
                self.state.cash += p_ask * self.qty
                self.state.inventory -= self.qty
                self.state.trade_count += 1
                self.state.realized_pnl = self.state.equity(wap) - 100_000.0
                self.state.recent_trades.appendleft(Trade(time.time(), "SELL", p_ask, self.qty))

        # Nếu giá Ask thực tế <= giá Bid của Bot -> Bot Mua được
        if best_ask <= p_bid:
            # Ràng buộc tồn kho: Nếu mua làm inventory > max_inventory thì cấm
            if self.state.inventory + self.qty <= self.max_inventory:
                self.state.cash -= p_bid * self.qty
                self.state.inventory += self.qty
                self.state.trade_count += 1
                self.state.realized_pnl = self.state.equity(wap) - 100_000.0
                self.state.recent_trades.appendleft(Trade(time.time(), "BUY", p_bid, self.qty))


class AIBot:
    """Bot giao dịch thông minh, co giãn Spread dựa vào AI Risk Score."""
    def __init__(self):
        self.state = BotState()
        self.max_inventory = 0.5
        self.qty = 0.01
        self.name = "AI-Assisted"
        self.last_action_msg = ""

    def update(self, wap: float, best_bid: float, best_ask: float, risk_score: float) -> None:
        # 1. Đọc Risk Score và định hình Spread (Risk Appetite tinh chỉnh)
        if risk_score < 50:
            half_spread = 0.00005  # Tấn công -> Ăn dày thanh khoản
            action_msg = "Tấn công gom thanh khoản"
        elif risk_score < 80:
            half_spread = 0.0001   # Bình thường
            action_msg = "Giữ nhịp bình thường"
        elif risk_score < 95:
            half_spread = 0.0005   # Phòng thủ -> Nới rộng spread
            action_msg = "Nới rộng Spread phòng thủ"
        else:
            half_spread = None    # Bão cực lớn (>=95) -> Hủy lệnh
            action_msg = "HỦY LỆNH, né bão"

        if action_msg != self.last_action_msg:
            self.state.log.appendleft(f"⚡ [{self.name}] {action_msg} — Risk={risk_score:.1f}")
            self.last_action_msg = action_msg

        if half_spread is None:
            self.state.current_ask_price = 0.0
            self.state.current_bid_price = 0.0
            return  # Không đặt lệnh

        p_ask = wap * (1 + half_spread)
        p_bid = wap * (1 - half_spread)
        
        self.state.current_ask_price = p_ask
        self.state.current_bid_price = p_bid

        # 2. Khớp lệnh
        if best_bid >= p_ask:
            if self.state.inventory - self.qty >= -self.max_inventory:
                self.state.cash += p_ask * self.qty
                self.state.inventory -= self.qty
                self.state.trade_count += 1
                self.state.realized_pnl = self.state.equity(wap) - 100_000.0
                self.state.recent_trades.appendleft(Trade(time.time(), "SELL", p_ask, self.qty))

        if best_ask <= p_bid:
            if self.state.inventory + self.qty <= self.max_inventory:
                self.state.cash -= p_bid * self.qty
                self.state.inventory += self.qty
                self.state.trade_count += 1
                self.state.realized_pnl = self.state.equity(wap) - 100_000.0
                self.state.recent_trades.appendleft(Trade(time.time(), "BUY", p_bid, self.qty))


class SimulatorEngine:
    def __init__(self):
        self.baseline_bot = BaselineBot()
        self.ai_bot = AIBot()
        self.tick_count = 0

    def step(self, wap: float, best_bid: float, best_ask: float, risk_score: float) -> Dict[str, Any]:
        """
        Cập nhật cả 2 Bot trong 1 tick và trả về state dictionary.
        """
        self.tick_count += 1
        
        # Khởi động cưỡng bức (Warm-up Bypass)
        if self.tick_count <= 10:
            effective_risk = 50.0
        else:
            effective_risk = risk_score
            
        self.baseline_bot.update(wap, best_bid, best_ask, effective_risk)
        self.ai_bot.update(wap, best_bid, best_ask, effective_risk)
        
        ai_trades = [{"timestamp": t.timestamp, "action": t.action, "price": t.price, "qty": t.qty} for t in self.ai_bot.state.recent_trades]
        # Ta cũng có thể lấy trade của baseline nếu cần, nhưng UI tập trung vào AI bot.
        
        return {
            "baseline": {
                "equity": self.baseline_bot.state.equity(wap),
                "realized_pnl": self.baseline_bot.state.realized_pnl,
                "trade_count": self.baseline_bot.state.trade_count,
                "inventory": self.baseline_bot.state.inventory,
            },
            "ai_bot": {
                "equity": self.ai_bot.state.equity(wap),
                "realized_pnl": self.ai_bot.state.realized_pnl,
                "trade_count": self.ai_bot.state.trade_count,
                "inventory": self.ai_bot.state.inventory,
                "current_bid_price": self.ai_bot.state.current_bid_price,
                "current_ask_price": self.ai_bot.state.current_ask_price,
                "recent_trades": ai_trades
            },
            "last_event": self.ai_bot.state.log[0] if self.ai_bot.state.log else "Khởi tạo hệ thống..."
        }
