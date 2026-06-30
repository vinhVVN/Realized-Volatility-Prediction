"""
QuantLens — FastAPI Application
================================
Tệp chính khởi tạo ứng dụng FastAPI.
- Cấu hình CORS để cho phép Frontend React (Vite) truy cập.
- Đăng ký lifespan để quản lý pool Redis an toàn.
- Mount các routers (REST và WebSocket).
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.api import rest_snapshot, ws_market
from app.config import settings

# Quản lý connection pool Redis tập trung (dành cho API endpoints)
# Endpoints có thể dùng chung instance này hoặc tự tạo,
# nhưng tốt nhất là khởi tạo trong lifespan để chắc chắn nó ready.

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Quản lý vòng đời của ứng dụng FastAPI.
    Chạy khi server start: Kết nối Redis.
    Chạy khi server stop: Ngắt kết nối Redis.
    """
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    
    # Kết nối Redis cho ws_market và rest_snapshot routers
    await ws_market.redis_store.connect()
    await rest_snapshot.redis_store.connect()
    
    yield  # Server đang chạy ở đây
    
    # Dọn dẹp khi server shutdown
    logger.info("Shutting down FastAPI server...")
    await ws_market.redis_store.disconnect()
    await rest_snapshot.redis_store.disconnect()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

# Cấu hình CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Đăng ký các endpoints
app.include_router(rest_snapshot.router)
app.include_router(ws_market.router)

@app.get("/health")
async def health_check():
    """Kiểm tra trạng thái của Backend."""
    return {"status": "ok", "app": settings.APP_NAME, "version": settings.APP_VERSION}

@app.post("/api/command")
async def handle_command(cmd: dict):
    """Nhận lệnh từ Trading Console và đẩy vào Redis Queue cho Simulator"""
    import orjson
    from app.api.ws_market import redis_store
    if getattr(redis_store, "_client", None) is None:
        return {"status": "error", "msg": "Redis not connected"}
    
    await redis_store._client.rpush("market:commands", orjson.dumps(cmd))
    return {"status": "queued"}
