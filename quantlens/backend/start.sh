#!/usr/bin/env bash
# ==============================================================================
# QuantLens — Render.com Background Worker Start Script
# Kích hoạt cả Collector (WebSocket Stream) và Logger (Supabase Sync) trên 1 Node.
# ==============================================================================

# Dừng toàn bộ script nếu có bất kỳ lệnh nào bị lỗi
set -e

echo "========================================"
echo "Starting QuantLens MLOps Pipeline..."
echo "========================================"

# Chạy Collector ngầm (&)
echo "[1/2] Starting Binance Data Collector in background..."
python -m scripts.run_collector &
COLLECTOR_PID=$!

# Đợi 5 giây để đảm bảo Collector đã đẩy snapshot ban đầu vào Redis
sleep 5

# Chạy Logger ngầm (&)
echo "[2/2] Starting Supabase Data Logger in background..."
python -m scripts.run_logger &
LOGGER_PID=$!

echo "========================================"
echo "Pipeline is running! (Collector PID: $COLLECTOR_PID, Logger PID: $LOGGER_PID)"
echo "========================================"

# Catch các signal từ Render để gracefully shutdown các process con
trap 'echo "Stopping processes..."; kill $COLLECTOR_PID $LOGGER_PID; wait $COLLECTOR_PID $LOGGER_PID; exit 0' SIGTERM SIGINT

# Chờ các process ngầm tiếp tục chạy. 
# Lệnh wait giúp Docker container/Render process không bị tắt ngay.
wait $COLLECTOR_PID $LOGGER_PID
