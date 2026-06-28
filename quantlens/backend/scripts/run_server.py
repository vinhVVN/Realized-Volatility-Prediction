"""
QuantLens — Server Runner
==========================
Script để chạy FastAPI server sử dụng Uvicorn.

Cách chạy:
    cd backend
    python -m scripts.run_server
"""

import sys
from pathlib import Path
import uvicorn
from loguru import logger

# Đảm bảo Python tìm thấy package 'app'
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.config import settings

def main():
    logger.info(f"Starting Uvicorn server for {settings.APP_NAME} v{settings.APP_VERSION}")
    
    # Reload=True nếu đang ở môi trường development
    is_dev = settings.ENV == "development"
    
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=is_dev,
        log_level=settings.LOG_LEVEL.lower(),
        # Khuyên dùng standard implementation (built on httptools and uvloop, if available)
        # uvloop không hỗ trợ native trên Windows, nhưng [standard] sẽ dùng chuẩn tốt nhất trên HĐH đó
    )

if __name__ == "__main__":
    main()
