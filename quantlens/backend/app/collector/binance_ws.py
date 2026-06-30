"""
QuantLens — Binance WebSocket Data Collector
=============================================
Trái tim của hệ thống thu thập dữ liệu thời gian thực.
Sử dụng asyncio + websockets để duy trì kết nối liên tục với Binance.

LUỒNG DỮ LIỆU CHÍNH:
═══════════════════════════════════════════════════════════════════
  Binance WS ──► _ws_listener()  ──► _event_queue (asyncio.Queue)
                                              │
                              ┌───────────────┘
                              ▼
                     _event_processor()
                              │
                    ┌─────────┴──────────┐
                    │                    │
              apply_delta()        resync trigger
              (LIVE state)         (GAP detected)
                              │
                              ▼
                    _resync_manager()
                    (fetch REST snapshot → drain buffer)

  Đồng thời (asyncio.gather):
  _feature_ticker()  ── mỗi 1s: compute() → RedisStore.push_both()

THUẬT TOÁN ĐỒNG BỘ (Binance Official):
  1. Connect WS → bắt đầu buffer events vào Queue
  2. Fetch REST snapshot qua httpx
  3. Drain buffer: apply snapshot → apply buffered events
  4. Streaming: apply delta liên tục
  5. Nếu gap detected → trigger resync (lại bước 2-4)

RESILIENCE:
  - WebSocket reconnect: exponential backoff + jitter
  - Redis unavailable: log warning, skip push, tiếp tục collect
  - Binance 24h disconnect: auto-reconnect
  - asyncio.Queue: decouples WS receiver từ event processor
"""

from __future__ import annotations

import asyncio
import random
import time
from typing import AsyncGenerator

import httpx
import orjson
import websockets
from loguru import logger
from websockets.exceptions import (
    ConnectionClosed,
    ConnectionClosedError,
    ConnectionClosedOK,
    WebSocketException,
)

from app.config import settings
from app.core.feature_engine import FeatureEngine
from app.core.order_book import OrderBook
from app.core.model_manager import ModelManager
from app.core.simulator import SimulatorEngine
from app.services.redis_store import RedisStore


class BinanceCollector:
    """
    Orchestrator cho toàn bộ pipeline: WS → OrderBook → FeatureEngine → Redis.

    Sử dụng:
        collector = BinanceCollector()
        await collector.run()   # Chạy mãi cho đến khi bị cancel
    """

    def __init__(self) -> None:
        self._symbol = settings.BINANCE_SYMBOL
        self._order_book = OrderBook(symbol=self._symbol)
        self._feature_engine = FeatureEngine(order_book=self._order_book)
        self._model_manager = ModelManager()
        self._simulator = SimulatorEngine()
        self._redis = RedisStore()

        # asyncio.Queue: buffer event giữa WS listener và processor
        # maxsize=0 = unlimited (SortedDict buffer trong OrderBook đã giới hạn)
        self._event_queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=0)

        # Event để signal các coroutine cần dừng
        self._stop_event = asyncio.Event()

        # Reconnection state
        self._reconnect_delay = settings.WS_RECONNECT_INITIAL_DELAY_S
        self._total_reconnects = 0

        # Metrics
        self._messages_received = 0
        self._features_pushed = 0
        self._start_time = time.monotonic()

    # ================================================================
    # Public Entry Point
    # ================================================================

    async def run(self) -> None:
        """
        Entry point chính. Chạy 3 coroutine đồng thời:
          1. _ws_stream_loop: duy trì kết nối WS, nhận events
          2. _event_processor: apply events vào OrderBook, trigger resync
          3. _feature_ticker: tính feature mỗi 1s và push Redis

        Sử dụng asyncio.gather với return_exceptions=False:
        Nếu bất kỳ coroutine nào raise, tất cả bị cancel.
        """
        logger.info(
            f"[Collector:{self._symbol.upper()}] Starting QuantLens Data Collector."
            f"\n  WS URL  : {settings.BINANCE_WS_DEPTH_URL}"
            f"\n  REST URL: {settings.BINANCE_REST_SNAPSHOT_URL}"
            f"\n  Redis   : {settings.REDIS_URL}"
        )

        # Kết nối Redis trước
        await self._redis.connect()

        try:
            await asyncio.gather(
                self._ws_stream_loop(),
                self._event_processor(),
                self._feature_ticker(),
                return_exceptions=False,
            )
        except asyncio.CancelledError:
            logger.info(f"[Collector:{self._symbol.upper()}] Cancelled gracefully.")
        finally:
            self._stop_event.set()
            await self._redis.disconnect()
            self._log_final_stats()

    async def stop(self) -> None:
        """Signal tất cả coroutine dừng lại."""
        self._stop_event.set()

    # ================================================================
    # Coroutine 1: WebSocket Stream Loop
    # ================================================================

    async def _ws_stream_loop(self) -> None:
        """
        Duy trì kết nối WebSocket với Binance.
        Reconnect tự động với exponential backoff khi mất kết nối.

        Binance guidelines:
          - Disconnect nếu không activity 30s → ping/pong dùng websockets tự xử lý
          - Disconnect sau 24h → reconnect hoàn toàn (flow bên dưới xử lý)
          - Rate limit: max 5 messages/s inbound (chúng ta chỉ subscribe, không send nhiều)
        """
        while not self._stop_event.is_set():
            try:
                await self._connect_and_stream()
                # Nếu _connect_and_stream() return bình thường → stream kết thúc (24h limit)
                logger.info(
                    f"[Collector:{self._symbol.upper()}] WS stream ended normally. "
                    f"Will reconnect in {self._reconnect_delay:.1f}s"
                )
            except (ConnectionClosed, ConnectionClosedOK, ConnectionClosedError) as e:
                logger.warning(
                    f"[Collector:{self._symbol.upper()}] WS connection closed: {e}. "
                    f"Reconnecting in {self._reconnect_delay:.1f}s..."
                )
            except WebSocketException as e:
                logger.error(
                    f"[Collector:{self._symbol.upper()}] WS error: {e}. "
                    f"Reconnecting in {self._reconnect_delay:.1f}s..."
                )
            except Exception as e:
                logger.exception(
                    f"[Collector:{self._symbol.upper()}] Unexpected WS error: {e}"
                )

            if self._stop_event.is_set():
                break

            # Exponential backoff với jitter để tránh thundering herd
            jitter = random.uniform(0, self._reconnect_delay * 0.1)
            await asyncio.sleep(self._reconnect_delay + jitter)

            # Tăng delay, không vượt quá max
            self._reconnect_delay = min(
                self._reconnect_delay * settings.WS_RECONNECT_BACKOFF_FACTOR,
                settings.WS_RECONNECT_MAX_DELAY_S,
            )
            self._total_reconnects += 1
            logger.info(
                f"[Collector:{self._symbol.upper()}] Reconnecting... "
                f"(attempt #{self._total_reconnects}, next delay={self._reconnect_delay:.1f}s)"
            )

    async def _connect_and_stream(self) -> None:
        """
        Kết nối WS và stream events vào queue.
        Hàm này return khi kết nối bị đóng.
        """
        url = settings.BINANCE_WS_DEPTH_URL
        logger.info(f"[Collector:{self._symbol.upper()}] Connecting to {url}")

        # Reset delay khi connect thành công
        async with websockets.connect(
            url,
            ping_interval=20,    # Binance requires ping/pong
            ping_timeout=10,
            close_timeout=5,
            max_size=2 ** 23,    # 8MB max message size (depth snapshot có thể lớn)
        ) as ws:
            logger.success(
                f"[Collector:{self._symbol.upper()}] ✓ WebSocket connected. "
                f"Streaming {self._symbol}@depth@{settings.BINANCE_DEPTH_INTERVAL}"
            )
            # Reset backoff khi connect thành công
            self._reconnect_delay = settings.WS_RECONNECT_INITIAL_DELAY_S

            async for raw_message in ws:
                if self._stop_event.is_set():
                    break

                # ★ HOT PATH: dùng orjson.loads thay json.loads (3-5x faster)
                # orjson.loads nhận cả str lẫn bytes
                event: dict = orjson.loads(raw_message)
                self._messages_received += 1

                # Đẩy vào queue — không blocking (put_nowait)
                # Nếu queue đầy (maxsize > 0), drop event cũ nhất
                try:
                    self._event_queue.put_nowait(event)
                except asyncio.QueueFull:
                    # Queue đầy = event processor đang lag → drop oldest
                    self._event_queue.get_nowait()
                    self._event_queue.put_nowait(event)
                    logger.warning(
                        f"[Collector:{self._symbol.upper()}] Event queue full. "
                        f"Dropped oldest event."
                    )

                # Log metrics mỗi 1000 messages
                if self._messages_received % 1000 == 0:
                    elapsed = time.monotonic() - self._start_time
                    rate = self._messages_received / elapsed
                    logger.info(
                        f"[Collector:{self._symbol.upper()}] "
                        f"Messages received: {self._messages_received:,} "
                        f"({rate:.1f} msg/s)"
                    )

    # ================================================================
    # Coroutine 2: Event Processor
    # ================================================================

    async def _event_processor(self) -> None:
        """
        Lấy events từ queue và apply vào OrderBook.
        Phát hiện gap → trigger resync (fetch snapshot mới).

        Chạy liên tục. Khi queue rỗng, await queue.get() sẽ block
        (không tốn CPU) cho đến khi có event mới.
        """
        logger.info(f"[EventProcessor:{self._symbol.upper()}] Started.")

        # Khởi động: fetch snapshot ban đầu
        # OrderBook bắt đầu ở BUFFERING state → sẽ buffer events WS
        # trong khi ta fetch snapshot
        await self._fetch_and_apply_snapshot()

        while not self._stop_event.is_set():
            try:
                # Timeout để check stop_event định kỳ
                event = await asyncio.wait_for(
                    self._event_queue.get(),
                    timeout=5.0
                )
            except asyncio.TimeoutError:
                continue  # Không có event mới → loop lại để check stop_event

            # Apply delta vào OrderBook
            success = self._order_book.apply_delta(event)

            if not success:
                # Gap detected → cần resync
                logger.warning(
                    f"[EventProcessor:{self._symbol.upper()}] "
                    f"Gap detected. Fetching new snapshot..."
                )
                # OrderBook đã chuyển sang RESYNCING state
                # Events mới vào sẽ được buffer bởi OrderBook
                await self._fetch_and_apply_snapshot()

            self._event_queue.task_done()

    async def _fetch_and_apply_snapshot(self) -> bool:
        """
        Fetch REST snapshot từ Binance và apply vào OrderBook.
        Retry tối đa 3 lần nếu gặp lỗi mạng.

        Returns:
            True nếu thành công.
        """
        max_retries = 3
        for attempt in range(1, max_retries + 1):
            try:
                snapshot = await self._get_rest_snapshot()
                if snapshot:
                    self._order_book.apply_snapshot(snapshot)
                    logger.success(
                        f"[EventProcessor:{self._symbol.upper()}] "
                        f"Snapshot applied (attempt {attempt}/{max_retries}). "
                        f"lastUpdateId={snapshot.get('lastUpdateId')}"
                    )
                    return True

            except httpx.TimeoutException as e:
                logger.warning(
                    f"[EventProcessor:{self._symbol.upper()}] "
                    f"Snapshot fetch timeout (attempt {attempt}/{max_retries}): {e}"
                )
            except httpx.RequestError as e:
                logger.error(
                    f"[EventProcessor:{self._symbol.upper()}] "
                    f"Snapshot fetch error (attempt {attempt}/{max_retries}): {e}"
                )
            except Exception as e:
                logger.exception(
                    f"[EventProcessor:{self._symbol.upper()}] "
                    f"Unexpected snapshot error: {e}"
                )

            if attempt < max_retries:
                wait = 2 ** attempt  # Exponential: 2s, 4s, 8s
                logger.info(f"Retrying in {wait}s...")
                await asyncio.sleep(wait)

        logger.critical(
            f"[EventProcessor:{self._symbol.upper()}] "
            f"Failed to fetch snapshot after {max_retries} attempts. "
            f"OrderBook will remain in RESYNCING state."
        )
        return False

    async def _get_rest_snapshot(self) -> dict | None:
        """
        Fetch Order Book snapshot từ Binance REST API.

        QUAN TRỌNG: Phải dùng async client (httpx.AsyncClient) để không
        blocking asyncio event loop trong khi chờ HTTP response.
        """
        url = settings.BINANCE_REST_SNAPSHOT_URL
        logger.debug(f"[Snapshot] Fetching from {url}")

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url)
            response.raise_for_status()

            # Dùng orjson để parse response body (nhanh hơn response.json())
            snapshot = orjson.loads(response.content)
            logger.debug(
                f"[Snapshot] Received: lastUpdateId={snapshot.get('lastUpdateId')}, "
                f"bids={len(snapshot.get('bids', []))}, "
                f"asks={len(snapshot.get('asks', []))}"
            )
            return snapshot

    # ================================================================
    # Coroutine 3: Feature Ticker
    # ================================================================

    async def _feature_ticker(self) -> None:
        """
        Chạy mỗi FEATURE_TICK_INTERVAL_S giây:
          1. Gọi FeatureEngine.compute()
          2. Gọi ModelManager để dự đoán AI
          3. Cập nhật SimulatorEngine
          4. Push kết quả vào Redis
        """
        interval = settings.FEATURE_TICK_INTERVAL_S
        logger.info(
            f"[FeatureTicker:{self._symbol.upper()}] Started. "
            f"Interval={interval}s"
        )

        next_tick = time.monotonic() + interval

        while not self._stop_event.is_set():
            # Tính toán feature
            feature_snap = self._feature_engine.compute()

            if feature_snap is not None:
                # Lấy book snapshot để push kèm
                book_snap = self._order_book.get_top_n(n=20)  # top 20 cho UI

                # AI Inference (Chạy trong thread pool để không block loop)
                features_dict = feature_snap.to_dict()
                ai_result = await asyncio.to_thread(self._model_manager.predict_full, features_dict)
                
                # Pop commands from Redis
                try:
                    while True:
                        cmd_data = await self._redis._client.lpop("market:commands")
                        if not cmd_data:
                            break
                        cmd = orjson.loads(cmd_data)
                        self._simulator.enqueue_command(cmd["type"], cmd["payload"])
                except Exception as e:
                    logger.error(f"Error popping commands: {e}")

                # Simulator Step
                sim_result = self._simulator.step(
                    wap=feature_snap.wap,
                    best_bid=feature_snap.bid_price1,
                    best_ask=feature_snap.ask_price1,
                    risk_score=ai_result["risk_score"]
                )

                # Push vào Redis
                await self._redis.push_full_state(feature_snap, book_snap, ai_result, sim_result)
                self._features_pushed += 1

                if self._features_pushed % 60 == 0:  # Log mỗi phút
                    logger.info(
                        f"[FeatureTicker:{self._symbol.upper()}] "
                        f"#{self._features_pushed} ticks | "
                        f"WAP={feature_snap.wap:.2f} | "
                        f"RV={feature_snap.realized_volatility:.6f} | "
                        f"Risk={ai_result['risk_score']} | "
                        f"Imbalance={feature_snap.volume_imbalance:+.4f}"
                    )
            else:
                logger.debug(
                    f"[FeatureTicker:{self._symbol.upper()}] "
                    f"Skipped tick (book not ready, state={self._order_book.state.name})"
                )

            # Drift-corrected sleep: ngủ đến đúng next_tick, không phải interval giây sau khi xong
            now = time.monotonic()
            sleep_time = max(0.0, next_tick - now)
            await asyncio.sleep(sleep_time)
            next_tick += interval  # Advance next tick time

    # ================================================================
    # Diagnostics
    # ================================================================

    def _log_final_stats(self) -> None:
        """Log thống kê khi shutdown."""
        elapsed = time.monotonic() - self._start_time
        logger.info(
            f"[Collector:{self._symbol.upper()}] Final Stats:"
            f"\n  Runtime        : {elapsed:.0f}s"
            f"\n  Messages recv  : {self._messages_received:,}"
            f"\n  Features pushed: {self._features_pushed:,}"
            f"\n  Reconnects     : {self._total_reconnects}"
            f"\n  Gap count      : {self._order_book.diagnostics()['gap_count']}"
        )
