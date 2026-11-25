"""Tests for async logging performance and non-blocking behavior."""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

import pytest

from quantrex.core.logging import configure, get_logger, reset, shutdown
from quantrex.core.logging import _config


@pytest.fixture(autouse=True)
def reset_logging() -> None:
    """Reset logging state before each test for isolation."""
    root = logging.getLogger()
    for handler in root.handlers[:]:
        root.removeHandler(handler)
    root.setLevel(logging.WARNING)
    _config.configured = False
    _config.queue_listener = None
    _config.log_queue = None
    _config.mode = None
    # Clean up log files
    for mode in ("backtest", "research", "mock", "live"):
        log_file = Path("logs") / f"{mode}.log"
        if log_file.exists():
            log_file.unlink()
    yield


class TestAsyncLogging:
    """Tests for async logging behavior."""

    @pytest.mark.asyncio
    async def test_async_logging_non_blocking(self) -> None:
        """Logging from async tasks should not block the event loop."""
        configure(mode="backtest")
        logger = get_logger("test.async")

        async def log_many():
            for i in range(100):
                logger.info("Async log message %d", i)
                # Small yield to allow event loop to process
                await asyncio.sleep(0)

        start = time.perf_counter()
        await log_many()
        elapsed = time.perf_counter() - start

        # Should complete quickly (non-blocking)
        # 100 logs with async sleep(0) should take < 100ms
        assert elapsed < 0.5, f"Logging took too long: {elapsed:.3f}s"

        # Give QueueListener time to process
        await asyncio.sleep(0.1)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text()
        # All 100 messages should be in the log
        assert content.count("Async log message") == 100

    @pytest.mark.asyncio
    async def test_concurrent_async_logging(self) -> None:
        """Multiple concurrent async tasks logging should work correctly."""
        configure(mode="backtest")
        logger = get_logger("test.concurrent")

        async def log_task(task_id: int, count: int):
            for i in range(count):
                logger.info("Task %d message %d", task_id, i)
                await asyncio.sleep(0)

        # Run 5 concurrent tasks, each logging 20 messages
        tasks = [log_task(i, 20) for i in range(5)]
        await asyncio.gather(*tasks)

        # Give QueueListener time to process
        await asyncio.sleep(0.1)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text()
        # All 100 messages should be in the log
        assert content.count("Task") == 100

    @pytest.mark.asyncio
    async def test_logging_under_load(self) -> None:
        """High-frequency logging should not lose messages."""
        configure(mode="backtest")
        logger = get_logger("test.load")

        async def rapid_logging():
            for i in range(500):
                logger.info("Rapid log %d", i)
                # No sleep - maximum throughput

        start = time.perf_counter()
        await rapid_logging()
        elapsed = time.perf_counter() - start

        # Should complete quickly
        assert elapsed < 1.0, f"Rapid logging took too long: {elapsed:.3f}s"

        # Give QueueListener time to process
        await asyncio.sleep(0.2)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text()
        # All 500 messages should be in the log
        assert content.count("Rapid log") == 500

    @pytest.mark.asyncio
    async def test_exception_logging_in_async(self) -> None:
        """Exception logging works correctly in async context."""
        configure(mode="backtest")
        logger = get_logger("test.async.exception")

        async def failing_task():
            try:
                raise ValueError("Async error")
            except ValueError:
                logger.exception("Caught async error with %s", "context")

        await failing_task()

        # Give QueueListener time to process
        await asyncio.sleep(0.1)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text()
        assert "ValueError" in content
        assert "Async error" in content
        assert "context" in content

    def test_queue_handler_performance(self) -> None:
        """QueueHandler.put_nowait should be very fast."""
        configure(mode="backtest")
        logger = get_logger("test.perf")

        # Time 1000 synchronous log calls
        start = time.perf_counter()
        for i in range(1000):
            logger.info("Performance test %d", i)
        elapsed = time.perf_counter() - start

        # Should be very fast (< 50ms for 1000 calls)
        assert elapsed < 0.05, f"QueueHandler too slow: {elapsed:.3f}s"

        # Give QueueListener time to process
        time.sleep(0.2)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text()
        assert content.count("Performance test") == 1000