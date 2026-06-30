"""
QuantLens — Async Redis Store
==============================
Lớp đóng gói toàn bộ giao tiếp với Redis.
Sử dụng redis-py v5 (async native) + orjson để serialize nhanh.

KEY NAMING CONVENTION:
  ql:{symbol}:features  → FeatureSnapshot (dict JSON)
  ql:{symbol}:book      → BookSnapshot top-N levels (dict JSON)

Thiết kế Pattern:
  - Singleton connection pool (tạo 1 lần, dùng nhiều lần)
  - Tất cả methods đều async — không blocking event loop
  - TTL tự động theo config → auto-expire nếu collector chết
  - orjson thay thế json stdlib để serialize nhanh 3-5x
"""

from __future__ import annotations

import orjson
import redis.asyncio as aioredis
from loguru import logger
from redis.asyncio import ConnectionPool
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.config import settings
from app.core.feature_engine import FeatureSnapshot
from app.core.order_book import BookSnapshot


class RedisStore:
    """
    Async Redis client wrapper cho QuantLens.

    Sử dụng Connection Pool để tái sử dụng connections.
    Thread-safe (redis-py v5 pool là thread-safe và asyncio-safe).
    """

    def __init__(self) -> None:
        self._pool: ConnectionPool | None = None
        self._client: aioredis.Redis | None = None

    async def connect(self) -> None:
        """
        Khởi tạo connection pool. Gọi 1 lần khi startup.
        Sử dụng trong FastAPI lifespan hoặc collector startup.
        """
        self._pool = ConnectionPool.from_url(
            settings.REDIS_URL,
            max_connections=settings.REDIS_MAX_CONNECTIONS,
            decode_responses=False,   # Trả về bytes — orjson làm việc với bytes
            socket_connect_timeout=5,
            socket_timeout=5,
            retry_on_timeout=True,    # Tự retry khi timeout
        )
        self._client = aioredis.Redis(connection_pool=self._pool)

        # Ping để verify connection ngay khi startup
        await self._client.ping()
        logger.success(
            f"[RedisStore] Connected to Redis at {settings.REDIS_URL}. "
            f"Pool max_connections={settings.REDIS_MAX_CONNECTIONS}"
        )

    async def disconnect(self) -> None:
        """Đóng connection pool. Gọi khi shutdown."""
        if self._client:
            await self._client.aclose()
        if self._pool:
            await self._pool.aclose()
        logger.info("[RedisStore] Disconnected from Redis.")

    # ================================================================
    # Write Operations
    # ================================================================

    async def push_features(self, snapshot: FeatureSnapshot) -> bool:
        """
        Lưu FeatureSnapshot vào Redis.

        Key: ql:{symbol}:features
        TTL: REDIS_FEATURES_TTL_S giây (auto-expire khi collector ngắt)

        Returns:
            True nếu thành công, False nếu có lỗi Redis.
        """
        if not self._client:
            logger.error("[RedisStore] Not connected. Call connect() first.")
            return False

        key = settings.REDIS_FEATURES_KEY
        try:
            # orjson.dumps: nhanh 3-5x so với json.dumps, trả về bytes
            data = orjson.dumps(
                snapshot.to_dict(),
                option=orjson.OPT_SERIALIZE_NUMPY,  # Hỗ trợ numpy float64
            )
            await self._client.set(key, data, ex=settings.REDIS_FEATURES_TTL_S)
            return True

        except (RedisConnectionError, RedisTimeoutError) as e:
            logger.warning(f"[RedisStore] push_features failed: {e}")
            return False

    async def push_book(self, snapshot: BookSnapshot) -> bool:
        """
        Lưu BookSnapshot (top-N levels) vào Redis.

        Key: ql:{symbol}:book
        Format: {"bids": [[price, qty], ...], "asks": [[price, qty], ...], ...}
        """
        if not self._client:
            return False

        key = settings.REDIS_BOOK_KEY
        try:
            data = orjson.dumps(
                {
                    "symbol": snapshot.symbol,
                    "timestamp_ms": snapshot.timestamp_ms,
                    "last_update_id": snapshot.last_update_id,
                    # Chuyển NamedTuple thành [price, qty] list để frontend dễ parse
                    "bids": [[lv.price, lv.qty] for lv in snapshot.bids],
                    "asks": [[lv.price, lv.qty] for lv in snapshot.asks],
                    "mid_price": snapshot.mid_price,
                    "spread": snapshot.spread,
                    "spread_abs": snapshot.spread_abs,
                    "is_synced": snapshot.is_synced,
                },
                option=orjson.OPT_SERIALIZE_NUMPY,
            )
            await self._client.set(key, data, ex=settings.REDIS_BOOK_TTL_S)
            return True

        except (RedisConnectionError, RedisTimeoutError) as e:
            logger.warning(f"[RedisStore] push_book failed: {e}")
            return False

    async def push_full_state(
        self, feature_snap: FeatureSnapshot, book_snap: BookSnapshot, ai_data: dict, sim_data: dict
    ) -> None:
        """
        Push toàn bộ state (features, book, ai, sim) trong 1 pipeline.
        """
        if not self._client:
            return

        feature_data = orjson.dumps(
            feature_snap.to_dict(), option=orjson.OPT_SERIALIZE_NUMPY
        )
        book_data = orjson.dumps(
            {
                "symbol": book_snap.symbol,
                "timestamp_ms": book_snap.timestamp_ms,
                "last_update_id": book_snap.last_update_id,
                "bids": [[lv.price, lv.qty] for lv in book_snap.bids],
                "asks": [[lv.price, lv.qty] for lv in book_snap.asks],
                "mid_price": book_snap.mid_price,
                "spread": book_snap.spread,
                "spread_abs": book_snap.spread_abs,
                "is_synced": book_snap.is_synced,
            },
            option=orjson.OPT_SERIALIZE_NUMPY,
        )
        ai_data_json = orjson.dumps(ai_data, option=orjson.OPT_SERIALIZE_NUMPY)
        sim_data_json = orjson.dumps(sim_data, option=orjson.OPT_SERIALIZE_NUMPY)

        try:
            async with self._client.pipeline(transaction=False) as pipe:
                pipe.set(settings.REDIS_FEATURES_KEY, feature_data, ex=settings.REDIS_FEATURES_TTL_S)
                pipe.set(settings.REDIS_BOOK_KEY, book_data, ex=settings.REDIS_BOOK_TTL_S)
                pipe.set("ql:ai", ai_data_json, ex=settings.REDIS_FEATURES_TTL_S)
                pipe.set("ql:sim", sim_data_json, ex=settings.REDIS_FEATURES_TTL_S)
                await pipe.execute()

        except (RedisConnectionError, RedisTimeoutError) as e:
            logger.warning(f"[RedisStore] push_full_state pipeline failed: {e}")

    # ================================================================
    # Read Operations (dùng bởi FastAPI WebSocket endpoint)
    # ================================================================

    async def get_features(self) -> dict | None:
        """
        Đọc FeatureSnapshot từ Redis.
        Returns None nếu key không tồn tại hoặc đã expire.
        """
        if not self._client:
            return None
        try:
            raw = await self._client.get(settings.REDIS_FEATURES_KEY)
            if raw is None:
                return None
            return orjson.loads(raw)
        except (RedisConnectionError, RedisTimeoutError, orjson.JSONDecodeError) as e:
            logger.warning(f"[RedisStore] get_features failed: {e}")
            return None

    async def get_book(self) -> dict | None:
        """
        Đọc BookSnapshot từ Redis.
        Returns None nếu key không tồn tại hoặc đã expire.
        """
        if not self._client:
            return None
        try:
            raw = await self._client.get(settings.REDIS_BOOK_KEY)
            if raw is None:
                return None
            return orjson.loads(raw)
        except (RedisConnectionError, RedisTimeoutError, orjson.JSONDecodeError) as e:
            logger.warning(f"[RedisStore] get_book failed: {e}")
            return None

    async def get_market_data(self) -> dict | None:
        """
        Đọc cả features lẫn book trong 1 round-trip bằng pipeline.
        Được dùng bởi FastAPI WebSocket để đẩy data đầy đủ xuống frontend.
        """
        if not self._client:
            return None
        try:
            async with self._client.pipeline(transaction=False) as pipe:
                pipe.get(settings.REDIS_FEATURES_KEY)
                pipe.get(settings.REDIS_BOOK_KEY)
                pipe.get("ql:ai")
                pipe.get("ql:sim")
                results = await pipe.execute()

            features_raw, book_raw, ai_raw, sim_raw = results

            if features_raw is None and book_raw is None:
                return None

            payload: dict = {}
            if features_raw:
                payload["features"] = orjson.loads(features_raw)
            if book_raw:
                payload["book"] = orjson.loads(book_raw)
            if ai_raw:
                payload["ai"] = orjson.loads(ai_raw)
            if sim_raw:
                payload["sim"] = orjson.loads(sim_raw)
            return payload

        except (RedisConnectionError, RedisTimeoutError) as e:
            logger.warning(f"[RedisStore] get_market_data pipeline failed: {e}")
            return None

    # ================================================================
    # Health Check
    # ================================================================

    async def ping(self) -> bool:
        """Kiểm tra kết nối Redis còn sống không."""
        if not self._client:
            return False
        try:
            return await self._client.ping()
        except Exception:
            return False
