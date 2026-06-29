"""
QuantLens — AI Model Manager
================================
Tích hợp mô hình LightGBM tĩnh (Dummy Model) để Inference (dự báo) 
mức độ biến động (Volatility) thời gian thực.
"""

import os
from pathlib import Path
from typing import Dict, Any, Tuple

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

    def predict(self, features: Dict[str, Any]) -> Tuple[float, bool]:
        """
        Nhận JSON features từ Redis, biến đổi thành mảng 2D cho model.predict().
        Xử lý lỗi Feature Shape Mismatch bằng cách padding số 0.
        Trả về Tuple: (rv_pred, is_fallback)
        """
        # Nếu không có model (chưa tải lên) -> Trả về kết quả rule-based đơn giản
        if self.model is None:
            # Simple heuristic: RV hiện tại + 10% nhiễu
            current_rv = features.get("realized_volatility", 0.0)
            return current_rv * 1.1, True

        try:
            # 1. Trích xuất các features hiện tại
            wap = features.get("wap", 0.0)
            spread = features.get("spread_rel", 0.0)
            imb = features.get("volume_imbalance", 0.0)
            rv = features.get("realized_volatility", 0.0)
            
            # Khởi tạo vector đặc trưng với kích thước đúng bằng expected_features
            # Dùng np.zeros để đảm bảo độ an toàn tuyệt đối về Shape Mismatch
            input_array = np.zeros(max(4, self.expected_features))
            
            # Map 4 features cơ bản vào các index đầu tiên (Dummy Mapping)
            input_array[0] = wap
            input_array[1] = spread
            input_array[2] = imb
            input_array[3] = rv
            
            # Cắt array nếu vô tình nó lớn hơn expected_features (Rất hiếm)
            input_array = input_array[:self.expected_features]
                
            # LightGBM cần input mảng 2D: (1, num_features)
            input_2d = input_array.reshape(1, -1)
            
            # 3. Predict
            prediction = self.model.predict(input_2d)
            
            # Đảm bảo kết quả là số vô hướng và >= 0
            rv_pred = max(0.0, float(prediction[0]))
            return rv_pred, False

        except Exception as e:
            logger.exception(f"[ModelManager] Predict error: {e}")
            # Fallback
            return features.get("realized_volatility", 0.0) * 1.1, True

    def predict_full(self, features: Dict[str, Any]) -> Dict[str, Any]:
        """
        Thực hiện dự báo và trả về toàn bộ bộ thông tin (Risk Score, Top Drivers)
        để phục vụ Phase 4 XAI.
        """
        # 1. Dự báo Volatility
        forecast_rv, is_fallback = self.predict(features)
        
        # 2. Tính Risk Score & Regime
        risk_score, regime = self.xai_engine.compute_risk_score(forecast_rv)
        
        # 3. Trích xuất XAI Drivers
        top_drivers = self.xai_engine.update_and_get_drivers(features)
        
        # Nếu model thất bại, thông báo khẩn cấp cho UI
        if is_fallback:
            top_drivers.insert(0, "🔴 BÁO ĐỘNG: AI Model lỗi, đang dùng dữ liệu dự phòng!")
        
        return {
            "forecast_rv": forecast_rv,
            "risk_score": risk_score,
            "regime": regime,
            "top_drivers": top_drivers
        }
