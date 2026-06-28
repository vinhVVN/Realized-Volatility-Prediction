"""
QuantLens — Data Collector Entry Point
=======================================
Script để kích hoạt toàn bộ pipeline thu thập dữ liệu.

Cách chạy (từ thư mục backend/):
    # Đảm bảo đã có file .env (copy từ .env.example)
    cp ../.env.example .env

    # Cài dependencies
    pip install -r requirements.txt

    # Chạy collector (phải có Redis đang chạy)
    python -m scripts.run_collector

    # Hoặc với symbol khác:
    BINANCE_SYMBOL=ethusdt python -m scripts.run_collector

    # Hoặc với log level DEBUG để xem chi tiết:
    LOG_LEVEL=DEBUG python -m scripts.run_collector

Verify dữ liệu trong Redis (sau ~5 giây):
    redis-cli get ql:btcusdt:features
    redis-cli get ql:btcusdt:book
"""

from __future__ import annotations

import asyncio
import signal
import sys
from pathlib import Path

from loguru import logger

# Đảm bảo Python tìm thấy package 'app' khi chạy từ backend/
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.collector.binance_ws import BinanceCollector
from app.config import settings


# ============================================================
# Loguru Setup
# ============================================================

def _setup_logging() -> None:
    """Cấu hình loguru với format đẹp, có màu, có timestamp."""
    logger.remove()  # Xóa handler mặc định

    # Console handler — colorized, human-readable
    logger.add(
        sys.stderr,
        level=settings.LOG_LEVEL,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{line}</cyan> - "
            "<level>{message}</level>"
        ),
        colorize=True,
        enqueue=True,   # Thread-safe logging
    )

    # File handler — full detail, rotation hàng ngày
    log_dir = Path(__file__).parent.parent / "logs"
    log_dir.mkdir(exist_ok=True)
    logger.add(
        log_dir / "collector_{time:YYYY-MM-DD}.log",
        level="DEBUG",
        rotation="00:00",    # Rotate lúc nửa đêm
        retention="7 days",  # Giữ log 7 ngày
        compression="gz",
        enqueue=True,
    )


# ============================================================
# Main Entry Point
# ============================================================

async def main() -> None:
    """Main coroutine: khởi tạo và chạy collector."""
    _setup_logging()

    logger.info("=" * 60)
    logger.info(f"  QuantLens Data Collector v{settings.APP_VERSION}")
    logger.info(f"  Symbol  : {settings.BINANCE_SYMBOL.upper()}")
    logger.info(f"  Redis   : {settings.REDIS_URL}")
    logger.info(f"  Env     : {settings.ENV}")
    logger.info(f"  LogLevel: {settings.LOG_LEVEL}")
    logger.info("=" * 60)

    collector = BinanceCollector()

    # ── Graceful Shutdown (Ctrl+C hoặc SIGTERM) ──────────────────
    loop = asyncio.get_running_loop()

    def _shutdown_handler(sig_name: str) -> None:
        logger.warning(f"Received {sig_name}. Initiating graceful shutdown...")
        asyncio.create_task(collector.stop())

    # Đăng ký signal handlers (chỉ hoạt động trên Unix/Mac)
    # Windows không hỗ trợ add_signal_handler → dùng try/except
    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(
                sig,
                lambda s=sig: _shutdown_handler(signal.Signals(s).name)
            )
        logger.debug("Signal handlers registered (SIGINT, SIGTERM).")
    except NotImplementedError:
        # Windows — signal handling qua try/except KeyboardInterrupt trong asyncio.run()
        logger.debug("Signal handlers not supported on Windows. Use Ctrl+C to stop.")

    # ── Start Collector ───────────────────────────────────────────
    try:
        await collector.run()
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received. Shutting down...")
        await collector.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        # Bắt KeyboardInterrupt ở level cao nhất để tránh traceback xấu
        logger.info("Collector stopped by user.")
        sys.exit(0)
