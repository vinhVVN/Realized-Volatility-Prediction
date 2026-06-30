import uuid
from dataclasses import dataclass, field
from collections import deque
from typing import Dict, Any, List, Tuple
import time

@dataclass
class Trade:
    timestamp: float
    action: str
    price: float
    qty: float

@dataclass
class Order:
    id: str
    action: str  # "BUY" or "SELL"
    price: float
    qty: float

@dataclass
class UserTraderState:
    cash: float = 100_000.0
    inventory: float = 0.0
    average_entry_price: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    trade_count: int = 0
    log: deque = field(default_factory=lambda: deque(maxlen=20))
    recent_trades: deque = field(default_factory=lambda: deque(maxlen=20))
    active_orders: List[Order] = field(default_factory=list)
    ai_guard_active: bool = True

    def update_pnl(self, current_wap: float):
        if abs(self.inventory) < 1e-6:
            self.inventory = 0.0
            self.unrealized_pnl = 0.0
            self.average_entry_price = 0.0
        else:
            self.unrealized_pnl = self.inventory * (current_wap - self.average_entry_price)

    def equity(self, current_wap: float) -> float:
        return self.cash + (self.inventory * current_wap)

class SimulatorEngine:
    def __init__(self):
        self.user_state = UserTraderState()
        self.tick_count = 0
        self.last_ai_msg = ""
        self.pending_commands: deque = deque()

    def enqueue_command(self, cmd_type: str, payload: Any):
        self.pending_commands.append((cmd_type, payload))

    def _execute_trade(self, action: str, price: float, qty: float):
        if action == "BUY":
            cost = price * qty
            self.user_state.cash -= cost
            
            if self.user_state.inventory >= 0:
                total_val = (self.user_state.inventory * self.user_state.average_entry_price) + cost
                self.user_state.inventory += qty
                self.user_state.average_entry_price = total_val / self.user_state.inventory
            else:
                close_qty = min(abs(self.user_state.inventory), qty)
                profit = close_qty * (self.user_state.average_entry_price - price)
                self.user_state.realized_pnl += profit
                
                self.user_state.inventory += qty
                
                if abs(self.user_state.inventory) < 1e-6:
                    self.user_state.inventory = 0.0
                    self.user_state.average_entry_price = 0.0
                elif self.user_state.inventory > 0:
                    self.user_state.average_entry_price = price

        elif action == "SELL":
            revenue = price * qty
            self.user_state.cash += revenue
            
            if self.user_state.inventory <= 0:
                total_val = (abs(self.user_state.inventory) * self.user_state.average_entry_price) + revenue
                self.user_state.inventory -= qty
                self.user_state.average_entry_price = total_val / abs(self.user_state.inventory)
            else:
                close_qty = min(self.user_state.inventory, qty)
                profit = close_qty * (price - self.user_state.average_entry_price)
                self.user_state.realized_pnl += profit
                
                self.user_state.inventory -= qty
                
                if abs(self.user_state.inventory) < 1e-6:
                    self.user_state.inventory = 0.0
                    self.user_state.average_entry_price = 0.0
                elif self.user_state.inventory < 0:
                    self.user_state.average_entry_price = price

        self.user_state.trade_count += 1
        self.user_state.recent_trades.appendleft(Trade(time.time(), action, price, qty))
        self.user_state.log.appendleft(f"[USER] Khớp lệnh {action} {qty} BTC @ ${price:.2f}")

    def _process_commands(self, wap: float):
        while self.pending_commands:
            cmd_type, payload = self.pending_commands.popleft()
            if cmd_type == 'TOGGLE_GUARD':
                self.user_state.ai_guard_active = bool(payload)
                msg = f"[USER] AI Guard đã được {'BẬT' if payload else 'TẮT'}."
                self.user_state.log.appendleft(msg)
            elif cmd_type == 'MARKET_BUY':
                qty = float(payload)
                self._execute_trade("BUY", wap, qty)
            elif cmd_type == 'MARKET_SELL':
                qty = float(payload)
                self._execute_trade("SELL", wap, qty)
            elif cmd_type == 'LIMIT_BUY':
                self.user_state.active_orders.append(Order(str(uuid.uuid4())[:8], "BUY", payload['price'], payload['qty']))
                self.user_state.log.appendleft(f"[USER] Đặt Limit BUY {payload['qty']} BTC @ ${payload['price']:.2f}")
            elif cmd_type == 'LIMIT_SELL':
                self.user_state.active_orders.append(Order(str(uuid.uuid4())[:8], "SELL", payload['price'], payload['qty']))
                self.user_state.log.appendleft(f"[USER] Đặt Limit SELL {payload['qty']} BTC @ ${payload['price']:.2f}")
            elif cmd_type == 'CANCEL_ORDER':
                self.user_state.active_orders = [o for o in self.user_state.active_orders if o.id != payload]

    def _cross_limit_orders(self, best_bid: float, best_ask: float):
        remaining_orders = []
        for order in self.user_state.active_orders:
            executed = False
            if order.action == "BUY" and best_ask <= order.price:
                self._execute_trade("BUY", order.price, order.qty)
                executed = True
            elif order.action == "SELL" and best_bid >= order.price:
                self._execute_trade("SELL", order.price, order.qty)
                executed = True
            
            if not executed:
                remaining_orders.append(order)
                
        self.user_state.active_orders = remaining_orders

    def ai_guard_orchestrator(self, wap: float, risk_score: float) -> Tuple[float, float]:
        if risk_score < 40:
            recommended_half_spread = 0.00005
            ai_status = f"[AI]: Thị trường ổn định. Vùng mua tối ưu quanh ${wap*(1-recommended_half_spread):.2f}. Sẵn sàng đỡ lệnh."
        elif risk_score < 75:
            recommended_half_spread = 0.0002
            ai_status = f"[AI]: Đang có biến động nhẹ. Khuyến nghị nới spread ra xa WAP."
        else:
            recommended_half_spread = None
            ai_status = f"🚨 [AI ALERT]: Biến động vọt ngưỡng (Risk={risk_score:.1f})! Rút toàn bộ thanh khoản."

        if ai_status != self.last_ai_msg:
            self.user_state.log.appendleft(ai_status)
            self.last_ai_msg = ai_status

        if self.user_state.ai_guard_active and risk_score >= 75:
            if len(self.user_state.active_orders) > 0:
                self.user_state.active_orders.clear()
                self.user_state.log.appendleft(f"🚨 [AI ALERT]: Bão thanh khoản! Đã chủ động hủy toàn bộ lệnh chờ để bảo vệ vốn!")

        if recommended_half_spread is not None:
            bid = wap * (1 - recommended_half_spread)
            ask = wap * (1 + recommended_half_spread)
        else:
            bid = 0.0
            ask = 0.0
            
        return bid, ask

    def step(self, wap: float, best_bid: float, best_ask: float, risk_score: float) -> Dict[str, Any]:
        self.tick_count += 1
        
        self._process_commands(wap)
        self._cross_limit_orders(best_bid, best_ask)
        
        self.user_state.update_pnl(wap)
        ai_bid, ai_ask = self.ai_guard_orchestrator(wap, risk_score)

        recent_trades_list = [{"timestamp": t.timestamp, "action": t.action, "price": t.price, "qty": t.qty} for t in self.user_state.recent_trades]
        active_orders_list = [{"id": o.id, "action": o.action, "price": o.price, "qty": o.qty} for o in self.user_state.active_orders]

        return {
            "user": {
                "equity": self.user_state.equity(wap),
                "realized_pnl": self.user_state.realized_pnl,
                "unrealized_pnl": self.user_state.unrealized_pnl,
                "trade_count": self.user_state.trade_count,
                "inventory": self.user_state.inventory,
                "ai_guard_active": self.user_state.ai_guard_active,
                "recent_trades": recent_trades_list,
                "active_orders": active_orders_list
            },
            "ai_copilot": {
                "recommended_bid": ai_bid,
                "recommended_ask": ai_ask,
            },
            "last_event": self.user_state.log[0] if self.user_state.log else "Khởi tạo Terminal..."
        }
