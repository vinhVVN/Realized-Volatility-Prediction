"""
QuantLens — AI Model Manager
================================
Tích hợp mô hình LightGBM tĩnh (Dummy Model) để Inference (dự báo) 
mức độ biến động (Volatility) thời gian thực.
"""

import os
from pathlib import Path
from typing import Dict, Any

import os
from pathlib import Path
from typing import Dict, Any

import joblib
import numpy as np
from loguru import logger

from app.core.xai_engine import XAIEngine

class ModelManager:
    def __init__(self, model_path: str = "models_weights/dummy_model.pkl"):
        # Resolve absolute path from project root
        self.project_root = Path(__file__).parent.parent.parent.parent
        self.model_path = self.project_root / model_path
        self.model = None
        self.expected_features = 0
        self.xai_engine = XAIEngine(history_size=60, rv_ceiling=0.005)
        
        self._load_model()

    def _load_model(self):
        """Load LightGBM model qua joblib. Xử lý an toàn nếu file không tồn tại."""
        try:
            if self.model_path.exists():
                self.model = joblib.load(self.model_path)
                
                # Cố gắng lấy số lượng features mà model cần
                if hasattr(self.model, 'num_feature'):
                    self.expected_features = self.model.num_feature()
                elif hasattr(self.model, 'n_features_'):
                    self.expected_features = self.model.n_features_
                elif hasattr(self.model, 'booster_'):
                    self.expected_features = self.model.booster_.num_feature()
                else:
                    self.expected_features = 100 # Default fallback
                    
                logger.info(f"[ModelManager] Loaded AI model from {self.model_path} (Expects {self.expected_features} features)")
            else:
                logger.warning(f"[ModelManager] Model file not found at {self.model_path}. Running in Dummy Mode (Rule-based).")
        except Exception as e:
            logger.error(f"[ModelManager] Failed to load model: {e}. Running in Dummy Mode.")

    def predict(self, features: Dict[str, Any]) -> float:
        """
        Nhận JSON features từ Redis, biến đổi thành mảng 2D cho model.predict().
        Xử lý lỗi Feature Shape Mismatch bằng cách padding số 0.
        """
        # Nếu không có model (chưa tải lên) -> Trả về kết quả rule-based đơn giản
        if self.model is None:
            # Simple heuristic: RV hiện tại + 10% nhiễu
            current_rv = features.get("realized_volatility", 0.0)
            return current_rv * 1.1

        try:
            # 1. Trích xuất các features hiện tại
            wap = features.get("wap", 0.0)
            spread = features.get("spread_rel", 0.0)
            imb = features.get("volume_imbalance", 0.0)
            rv = features.get("realized_volatility", 0.0)
            
            # Khởi tạo vector đặc trưng
            base_features = [wap, spread, imb, rv]
            
            # 2. Xử lý Padding (Shape Mismatch)
            # Mô hình Kaggle cũ có thể train trên 100+ cột.
            # Ta dùng np.pad để đắp thêm số 0 cho đủ shape, tránh văng lỗi ValueError
            if len(base_features) < self.expected_features:
                pad_width = self.expected_features - len(base_features)
                input_array = np.pad(base_features, (0, pad_width), 'constant', constant_values=0)
            else:
                input_array = np.array(base_features[:self.expected_features])
                
            # LightGBM cần input mảng 2D: (1, num_features)
            input_2d = input_array.reshape(1, -1)
            
            # 3. Predict
            prediction = self.model.predict(input_2d)
            
            # Đảm bảo kết quả là số vô hướng và >= 0
            rv_pred = max(0.0, float(prediction[0]))
            return rv_pred

        except Exception as e:
            logger.error(f"[ModelManager] Predict error: {e}")
            # Fallback
            return features.get("realized_volatility", 0.0)

    def predict_full(self, features: Dict[str, Any]) -> Dict[str, Any]:
        """
        Thực hiện dự báo và trả về toàn bộ bộ thông tin (Risk Score, Top Drivers)
        để phục vụ Phase 4 XAI.
        """
        # 1. Dự báo Volatility
        forecast_rv = self.predict(features)
        
        # 2. Tính Risk Score & Regime
        risk_score, regime = self.xai_engine.compute_risk_score(forecast_rv)
        
        # 3. Trích xuất XAI Drivers
        top_drivers = self.xai_engine.update_and_get_drivers(features)
        
        return {
            "forecast_rv": forecast_rv,
            "risk_score": risk_score,
            "regime": regime,
            "top_drivers": top_drivers
        }
