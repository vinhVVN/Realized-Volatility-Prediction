"""
QuantLens — Real-time MLOps Data Logger
==========================================
Thu thập dữ liệu Features từ Redis và ghi vào CSV định kỳ (ví dụ mỗi giây)
nhằm xây dựng Dataset huấn luyện mô hình LightGBM/NN dự đoán Volatility.
"""

import asyncio
import os
from pathlib import Path

import aiofiles
from loguru import logger

from app.config import settings
from app.services.redis_store import RedisStore

class DataLogger:
    def __init__(self, interval_s: float = 1.0, data_dir: str = "data"):
        self.interval_s = interval_s
        self.redis_store = RedisStore()
        self.is_running = False
        
        # Đảm bảo thư mục data tồn tại
        self.data_dir = Path(settings.APP_NAME.lower()).parent / data_dir
        if not self.data_dir.exists():
            # Nếu đang chạy từ backend/, thư mục data sẽ nằm ở root của quantlens
            self.data_dir = Path(__file__).parent.parent.parent.parent / data_dir
            self.data_dir.mkdir(parents=True, exist_ok=True)
            
        self.csv_path = self.data_dir / f"{settings.BINANCE_SYMBOL}_dataset.csv"
        
        # Header chuẩn xác map 1:1 với dict features
        self.headers = [
            "timestamp_ms", "symbol", "tick_count", "wap", 
            "bid_price1", "ask_price1", "mid_price", "spread_rel", "spread_abs", 
            "volume_imbalance", "total_bid_volume", "total_ask_volume",
            "log_return", "realized_volatility", "rv_window_size"
        ]

    async def _init_csv(self):
        """Khởi tạo file CSV và viết header nếu file chưa tồn tại."""
        if not self.csv_path.exists():
            async with aiofiles.open(self.csv_path, mode='w', encoding='utf-8') as f:
                await f.write(",".join(self.headers) + "\n")
            logger.info(f"[Logger] Created new dataset file: {self.csv_path}")

    async def run(self):
        """Vòng lặp thu thập dữ liệu chính."""
        self.is_running = True
        await self.redis_store.connect()
        await self._init_csv()
        
        logger.info(f"[Logger] Started logging to {self.csv_path} every {self.interval_s}s")
        
        try:
            while self.is_running:
                # 1. Fetch data từ Redis
                market_data = await self.redis_store.get_market_data()
                
                # 2. Extract features
                if market_data and "features" in market_data:
                    features = market_data["features"]
                    
                    # 3. Format ra CSV line
                    row = []
                    for col in self.headers:
                        val = features.get(col, "")
                        # Format float precision để tránh file quá to
                        if isinstance(val, float):
                            val = f"{val:.8f}"
                        row.append(str(val))
                        
                    csv_line = ",".join(row) + "\n"
                    
                    # 4. Append bất đồng bộ (không block loop)
                    async with aiofiles.open(self.csv_path, mode='a', encoding='utf-8') as f:
                        await f.write(csv_line)
                        
                else:
                    logger.debug("[Logger] No features available in Redis, skipping...")

                # Ngủ tới chu kỳ tiếp theo
                await asyncio.sleep(self.interval_s)
                
        except asyncio.CancelledError:
            logger.info("[Logger] Shutdown requested.")
        except Exception as e:
            logger.error(f"[Logger] Error: {e}")
        finally:
            await self.stop()

    async def stop(self):
        self.is_running = False
        await self.redis_store.disconnect()
        logger.info("[Logger] Stopped.")
