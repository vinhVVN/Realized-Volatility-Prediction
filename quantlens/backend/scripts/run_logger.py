"""
QuantLens — Data Logger Entry Point
====================================
Script để chạy Data Logger ngầm, liên tục thu thập dữ liệu từ Redis và ghi ra CSV.

Cách chạy:
    cd backend
    python -m scripts.run_logger
"""

import asyncio
import signal
import sys
from pathlib import Path

from loguru import logger

# Đảm bảo Python tìm thấy package 'app'
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.collector.data_logger import DataLogger
from app.config import settings

def _setup_logging() -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        level="INFO",
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan> - <level>{message}</level>",
        colorize=True,
    )

async def main():
    _setup_logging()
    
    logger.info("=" * 60)
    logger.info(f"  QuantLens MLOps Data Logger")
    logger.info(f"  Symbol  : {settings.BINANCE_SYMBOL.upper()}")
    logger.info(f"  Interval: 1.0s (1 tick/s)")
    logger.info("=" * 60)
    
    # Snapshot mỗi giây (khớp với nhịp Ticker của Feature Engine)
    logger_service = DataLogger(interval_s=1.0)
    
    loop = asyncio.get_running_loop()

    def _shutdown_handler():
        logger.warning("Initiating graceful shutdown...")
        asyncio.create_task(logger_service.stop())

    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _shutdown_handler)
    except NotImplementedError:
        pass # Windows

    try:
        await logger_service.run()
    except KeyboardInterrupt:
        await logger_service.stop()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
