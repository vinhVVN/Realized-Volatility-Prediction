"""
QuantLens — FastAPI WebSocket Market Stream
=============================================
Endpoint WebSocket để đẩy dữ liệu liên tục xuống Frontend.
Lấy dữ liệu từ Redis và áp dụng cơ chế throttling (throttle interval = 250ms).
"""

import asyncio
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from loguru import logger

from app.config import settings
from app.services.redis_store import RedisStore

router = APIRouter()
redis_store = RedisStore()

@router.websocket("/ws/market")
async def websocket_market_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint: /ws/market
    - Chấp nhận kết nối.
    - Lặp vô hạn mỗi `WS_PUSH_INTERVAL_MS`.
    - Đọc `features` và `book` từ Redis.
    - Dự báo AI (LightGBM).
    - Đẩy xuống client dạng JSON.
    """
    await websocket.accept()
    logger.info(f"[WS] Client connected: {websocket.client}")

    if redis_store._pool is None:
        await redis_store.connect()

    push_interval = settings.WS_PUSH_INTERVAL_MS / 1000.0  # Convert to seconds
    last_forecast_time = 0
    cached_ai_block = None

    try:
        while True:
            # Lấy data từ Redis
            market_data = await redis_store.get_market_data()

            if market_data:
                # Gửi xuống client trực tiếp (bao gồm features, book, ai, sim)
                await websocket.send_json(market_data)
            else:
                # Nếu không có data, gửi payload rỗng hoặc ping để báo server vẫn sống
                await websocket.send_json({"status": "waiting_for_data"})

            # Throttling: Nghỉ 250ms (mặc định) trước khi gửi batch tiếp theo
            await asyncio.sleep(push_interval)

    except WebSocketDisconnect:
        logger.info(f"[WS] Client disconnected normally: {websocket.client}")
    except RuntimeError as e:
        if "websocket.send" in str(e) or "client disconnected" in str(e).lower():
            logger.info(f"[WS] Client disconnected abruptly: {websocket.client}")
        else:
            logger.error(f"[WS] RuntimeError with client {websocket.client}: {e}")
    except Exception as e:
        logger.error(f"[WS] Error pushing to client {websocket.client}: {e}")
    finally:
        # FastAPI tự động đóng WebSocket khi thoát khỏi view function
        pass
