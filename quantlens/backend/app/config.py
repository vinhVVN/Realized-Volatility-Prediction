"""
QuantLens — Environment Configuration
======================================
Sử dụng pydantic-settings để đọc biến môi trường từ file .env.
Tất cả settings đều có giá trị default hợp lý để có thể chạy local
mà không cần cấu hình gì thêm.

Cách dùng:
    from app.config import settings
    print(settings.REDIS_URL)
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Toàn bộ cấu hình hệ thống QuantLens.
    Các giá trị được đọc theo thứ tự ưu tiên:
        1. Biến môi trường hệ thống (os.environ)
        2. File .env ở root project
        3. Giá trị default trong class này
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",  # Bỏ qua biến môi trường thừa, không raise lỗi
    )

    # ------------------------------------------------------------------ #
    # General                                                              #
    # ------------------------------------------------------------------ #
    APP_NAME: str = "QuantLens"
    APP_VERSION: str = "0.1.0"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    ENV: Literal["development", "production"] = "development"

    # ------------------------------------------------------------------ #
    # Binance Stream Settings                                              #
    # ------------------------------------------------------------------ #
    BINANCE_SYMBOL: str = Field(
        default="btcusdt",
        description="Trading pair symbol (lowercase). Dùng lowercase vì Binance WS yêu cầu.",
    )
    BINANCE_WS_BASE_URL: str = "wss://stream.binance.com:9443/ws"
    BINANCE_REST_BASE_URL: str = "https://api.binance.com"

    # Depth stream interval: "100ms" hoặc "1000ms"
    # 100ms = độ trễ thấp nhất, 10 events/giây. Lý tưởng cho Phase 1.
    BINANCE_DEPTH_INTERVAL: Literal["100ms", "1000ms"] = "100ms"

    # Số lượng levels tải về trong REST snapshot ban đầu
    # Chọn 1000 để đảm bảo bao phủ đủ rộng cho order book nội bộ
    BINANCE_SNAPSHOT_DEPTH: int = 1000

    # ------------------------------------------------------------------ #
    # Redis Settings                                                       #
    # ------------------------------------------------------------------ #
    REDIS_URL: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL. Dùng redis:// hoặc rediss:// (TLS).",
    )
    REDIS_KEY_PREFIX: str = "ql"           # "ql:btcusdt:features", "ql:btcusdt:book"
    REDIS_FEATURES_TTL_S: int = 30         # TTL của key features (giây). Auto-expire nếu collector chết.
    REDIS_BOOK_TTL_S: int = 10             # TTL của key book levels
    REDIS_MAX_CONNECTIONS: int = 10        # Connection pool size

    # ------------------------------------------------------------------ #
    # Feature Engine Settings                                              #
    # ------------------------------------------------------------------ #
    # Interval (giây) để tính features và đẩy vào Redis
    FEATURE_TICK_INTERVAL_S: float = 1.0

    # Số lượng levels để tính WAP và các features vi mô
    FEATURE_TOP_N_LEVELS: int = 5

    # Độ dài cửa sổ rolling cho Realized Volatility (số tick)
    # 600 tick × 1s/tick = 600 giây = 10 phút (khớp với bài Optiver)
    RV_WINDOW_SIZE: int = 600

    # ------------------------------------------------------------------ #
    # Order Book Settings                                                  #
    # ------------------------------------------------------------------ #
    # Số levels tối đa giữ trong Order Book nội bộ (Book Pruning)
    # Sau khoảng thời gian PRUNING_INTERVAL_S, xóa levels ngoài top N
    BOOK_MAX_LEVELS: int = 100

    # Interval (giây) để chạy pruning
    BOOK_PRUNING_INTERVAL_S: int = 60

    # ------------------------------------------------------------------ #
    # FastAPI WebSocket Settings                                           #
    # ------------------------------------------------------------------ #
    # Tần suất FastAPI đọc Redis và đẩy data xuống client (ms)
    WS_PUSH_INTERVAL_MS: int = 250

    # CORS origins cho phép (development: cho phép localhost)
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # ------------------------------------------------------------------ #
    # Reconnection & Resilience                                            #
    # ------------------------------------------------------------------ #
    WS_RECONNECT_INITIAL_DELAY_S: float = 1.0   # Delay đầu tiên khi reconnect
    WS_RECONNECT_MAX_DELAY_S: float = 60.0      # Tối đa không reconnect quá 60s
    WS_RECONNECT_BACKOFF_FACTOR: float = 2.0    # Mỗi lần fail nhân đôi delay

    # ------------------------------------------------------------------ #
    # Supabase Settings                                                    #
    # ------------------------------------------------------------------ #
    SUPABASE_URL: str = ""
    SUPABASE_KEY: str = ""

    # ------------------------------------------------------------------ #
    # Validators                                                           #
    # ------------------------------------------------------------------ #
    @field_validator("BINANCE_SYMBOL", mode="before")
    @classmethod
    def normalize_symbol(cls, v: str) -> str:
        """Đảm bảo symbol luôn lowercase (Binance WS yêu cầu lowercase)."""
        return v.lower().strip()

    @model_validator(mode="after")
    def validate_intervals(self) -> "Settings":
        """Đảm bảo các interval có giá trị hợp lệ."""
        if self.FEATURE_TICK_INTERVAL_S <= 0:
            raise ValueError("FEATURE_TICK_INTERVAL_S phải > 0")
        if self.WS_PUSH_INTERVAL_MS < 100:
            raise ValueError("WS_PUSH_INTERVAL_MS nên >= 100ms để tránh overload client")
        return self

    # ------------------------------------------------------------------ #
    # Computed Properties (không phải setting, không đọc từ .env)         #
    # ------------------------------------------------------------------ #
    @property
    def BINANCE_WS_DEPTH_URL(self) -> str:
        """URL đầy đủ của Binance Depth WebSocket stream."""
        return f"{self.BINANCE_WS_BASE_URL}/{self.BINANCE_SYMBOL}@depth@{self.BINANCE_DEPTH_INTERVAL}"

    @property
    def BINANCE_REST_SNAPSHOT_URL(self) -> str:
        """URL đầy đủ của Binance REST API để fetch snapshot."""
        symbol_upper = self.BINANCE_SYMBOL.upper()
        return (
            f"{self.BINANCE_REST_BASE_URL}/api/v3/depth"
            f"?symbol={symbol_upper}&limit={self.BINANCE_SNAPSHOT_DEPTH}"
        )

    @property
    def REDIS_FEATURES_KEY(self) -> str:
        """Redis key cho features của symbol hiện tại."""
        return f"{self.REDIS_KEY_PREFIX}:{self.BINANCE_SYMBOL}:features"

    @property
    def REDIS_BOOK_KEY(self) -> str:
        """Redis key cho order book top levels."""
        return f"{self.REDIS_KEY_PREFIX}:{self.BINANCE_SYMBOL}:book"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Factory function với @lru_cache để đảm bảo chỉ đọc .env một lần duy nhất.
    Dùng trong FastAPI Dependency Injection:
        from app.config import get_settings
        settings = Depends(get_settings)
    """
    return Settings()


# Singleton instance để import trực tiếp trong các module nội bộ
# (Collector, Feature Engine không cần FastAPI DI)
settings = get_settings()
