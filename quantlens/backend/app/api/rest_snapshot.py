"""
QuantLens — REST API Snapshot
==============================
Endpoint GET /api/snapshot cho phép Frontend gọi một lần lúc vừa load trang
để lấy trạng thái mới nhất ngay lập tức, thay vì phải chờ chu kỳ WS.
"""

from fastapi import APIRouter, HTTPException
from loguru import logger

from app.services.redis_store import RedisStore

router = APIRouter()
redis_store = RedisStore()

@router.get("/api/snapshot")
async def get_market_snapshot():
    """
    Trả về bộ data features và book hiện tại nhất từ Redis.
    """
    if redis_store._pool is None:
        await redis_store.connect()

    market_data = await redis_store.get_market_data()
    
    if not market_data:
        raise HTTPException(status_code=503, detail="Market data not available yet (Collector may be down)")
        
    return market_data
