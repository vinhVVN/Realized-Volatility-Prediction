"""
QuantLens — Explainable AI (XAI) & Risk Score Engine
======================================================
1. Risk Score: Chuẩn hóa forecast_rv thành điểm số 0-100.
2. XAI Engine: Dùng Z-Score trên history buffer để phát hiện 
   các đặc trưng thay đổi đột biến, từ đó giải thích lý do
   AI dự báo rủi ro cao/thấp (thay thế cho SHAP đắt đỏ).
"""

from collections import deque
import numpy as np
from typing import Dict, Any, List, Tuple

class XAIEngine:
    def __init__(self, history_size: int = 600, rv_ceiling: float = 0.02):
        """
        :param history_size: Số lượng ticks giữ lại (mặc định 600s = 10 phút).
        :param rv_ceiling: Ngưỡng RV (99th percentile) cơ sở.
        """
        self.history_size = history_size
        self.rv_ceiling = rv_ceiling
        
        # Buffer lưu trữ lịch sử để tính rolling mean & std
        self.history = {
            "wap": deque(maxlen=history_size),
            "spread_rel": deque(maxlen=history_size),
            "volume_imbalance": deque(maxlen=history_size),
            "log_return": deque(maxlen=history_size),
            "realized_volatility": deque(maxlen=history_size)
        }
        
        # Feature names mapping cho UX tốt hơn
        self.feature_names = {
            "wap": "Weighted Average Price (WAP)",
            "spread_rel": "Bid/Ask Spread",
            "volume_imbalance": "Order Imbalance",
            "log_return": "Log Return",
            "realized_volatility": "Realized Volatility"
        }

    def compute_risk_score(self, forecast_rv: float) -> Tuple[float, str]:
        """
        Chuẩn hóa RV dự báo thành Risk Score (0-100) và phân loại Regime.
        """
        # Tránh lỗi chia cho 0 hoặc RV âm
        safe_rv = max(0.0, forecast_rv)
        
        # Dynamic RV Ceiling: Chia RV hiện tại cho Rolling Max RV của lịch sử (hoặc rv_ceiling mặc định)
        dynamic_ceiling = self.rv_ceiling
        if len(self.history["realized_volatility"]) > 0:
            max_hist_rv = max(self.history["realized_volatility"])
            dynamic_ceiling = max(self.rv_ceiling, max_hist_rv * 1.5)
            
        # Risk Score tuyến tính
        score = min(100.0, (safe_rv / dynamic_ceiling) * 100.0)
        
        # Phân loại Regime
        if score < 50:
            regime = "Stable"
        elif score < 80:
            regime = "Watch"
        elif score < 95:
            regime = "Risky"
        else:
            regime = "Critical"
            
        return round(score, 1), regime

    def update_and_get_drivers(self, features: Dict[str, Any]) -> List[str]:
        """
        Cập nhật lịch sử và trả về Top Drivers dựa trên Z-Score.
        """
        drivers = []
        
        for feat_key, buffer in self.history.items():
            current_val = features.get(feat_key)
            if current_val is None:
                continue
                
            # Cần ít nhất 10 điểm dữ liệu mới bắt đầu tính Z-Score có ý nghĩa
            if len(buffer) > 10:
                hist_array = np.array(buffer)
                mean = np.mean(hist_array)
                std = np.std(hist_array)
                
                # Tránh chia cho 0 nếu std = 0
                if std > 1e-8:
                    z_score = (current_val - mean) / std
                    
                    # Ngưỡng Z-Score > 2.0 (tương đương 95% tin cậy có sự kiện bất thường)
                    if abs(z_score) > 2.0:
                        direction = "tăng vọt" if z_score > 0 else "giảm mạnh"
                        icon = "📈" if z_score > 0 else "📉"
                        
                        # Custom logic cho vài feature cụ thể
                        if feat_key == "spread_rel" and z_score > 2.0:
                            icon = "⚠️"
                            direction = "giãn rộng đột biến"
                        elif feat_key == "volume_imbalance":
                            if z_score > 2.0:
                                direction = "phe Mua áp đảo"
                            else:
                                direction = "phe Bán áp đảo"
                        
                        msg = f"{icon} {self.feature_names[feat_key]} {direction} (z={z_score:.1f}σ)"
                        drivers.append((abs(z_score), msg))
            
            # Cập nhật buffer
            buffer.append(current_val)
            
        # Sắp xếp theo độ lớn của Z-Score (tức là sự kiện nào bất thường nhất lên top)
        drivers.sort(key=lambda x: x[0], reverse=True)
        
        # Trả về top 3 messages (Bỏ qua điểm Z-score)
        return [msg for _, msg in drivers[:3]]

