"""
QuantLens — Supabase Data Logger
==========================================
Thu thập dữ liệu Features từ Redis và đẩy lên Supabase (PostgreSQL) định kỳ mỗi phút
để phục vụ quá trình huấn luyện mô hình LightGBM/NN.
"""

import asyncio
import datetime
from typing import Any, Dict

from loguru import logger
from supabase import create_client, Client

from app.config import settings
from app.services.redis_store import RedisStore


class DataLogger:
    def __init__(self, interval_s: float = 60.0):
        self.interval_s = interval_s
        self.redis_store = RedisStore()
        self.is_running = False
        
        # Kiểm tra config Supabase
        if not settings.SUPABASE_URL or not settings.SUPABASE_KEY:
            logger.warning("[Logger] SUPABASE_URL hoặc SUPABASE_KEY chưa được cấu hình!")
            
        # Khởi tạo Supabase client đồng bộ
        self.supabase: Client = create_client(
            settings.SUPABASE_URL,
            settings.SUPABASE_KEY
        )
        
        self.table_name = "binance_features"

    def _insert_to_supabase(self, data: Dict[str, Any]):
        """Hàm đồng bộ (Synchronous) gọi Supabase SDK."""
        return self.supabase.table(self.table_name).insert(data).execute()

    async def run(self):
        """Vòng lặp thu thập dữ liệu chính bất đồng bộ."""
        self.is_running = True
        await self.redis_store.connect()
        
        logger.info(f"[Logger] Started logging to Supabase ({self.table_name}) every {self.interval_s}s")
        
        try:
            while self.is_running:
                try:
                    # 1. Fetch data từ Redis
                    market_data = await self.redis_store.get_market_data()
                    
                    if market_data and "features" in market_data:
                        features = market_data["features"]
                        
                        # 2. Chuẩn bị payload khớp với schema Supabase:
                        # timestamp, symbol, wap, spread_rel, volume_imbalance, realized_volatility
                        ts_ms = features.get("timestamp_ms", 0)
                        iso_timestamp = datetime.datetime.fromtimestamp(ts_ms / 1000.0, tz=datetime.timezone.utc).isoformat()
                        
                        payload = {
                            "timestamp": iso_timestamp,
                            "symbol": features.get("symbol", settings.BINANCE_SYMBOL.upper()),
                            "wap": features.get("wap", 0.0),
                            "spread_rel": features.get("spread_rel", 0.0),
                            "volume_imbalance": features.get("volume_imbalance", 0.0),
                            "realized_volatility": features.get("realized_volatility", 0.0)
                        }
                        
                        # 3. Đẩy lên Supabase chạy trên thread pool để không block asyncio Event Loop
                        response = await asyncio.to_thread(self._insert_to_supabase, payload)
                        logger.debug(f"[Logger] Successfully inserted row into Supabase. Response: {response.data}")
                            
                    else:
                        logger.debug("[Logger] No features available in Redis, skipping...")
                        
                except Exception as loop_err:
                    # Bắt lỗi vòng lặp (vd rớt mạng Supabase) để không crash tiến trình
                    logger.error(f"[Logger] Error in logging cycle: {loop_err}. Will retry next cycle.")

                # Ngủ tới chu kỳ tiếp theo (ví dụ 60s)
                await asyncio.sleep(self.interval_s)
                
        except asyncio.CancelledError:
            logger.info("[Logger] Shutdown requested.")
        except Exception as e:
            logger.critical(f"[Logger] Fatal Error: {e}")
        finally:
            await self.stop()

    async def stop(self):
        self.is_running = False
        await self.redis_store.disconnect()
        logger.info("[Logger] Stopped.")
