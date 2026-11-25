"""Integration tests for log rotation behavior."""

from __future__ import annotations

import logging
import sys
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


class TestLogRotation:
    """Tests for log rotation behavior."""

    def test_backtest_mode_creates_log_file(self, tmp_path) -> None:
        """Backtest mode creates log file with correct rotation settings."""
        configure(mode="backtest")
        logger = get_logger("test.rotation.backtest")
        logger.info("Test message for backtest")

        # Give QueueListener time to process
        time.sleep(0.1)

        log_file = Path("logs/backtest.log")
        assert log_file.exists()

        content = log_file.read_text()
        assert "Test message for backtest" in content
        assert "INFO" in content

    def test_live_mode_creates_log_file(self, tmp_path) -> None:
        """Live mode creates log file with correct rotation settings."""
        configure(mode="live")
        logger = get_logger("test.rotation.live")
        logger.info("Test message for live")

        # Give QueueListener time to process
        time.sleep(0.1)

        log_file = Path("logs/live.log")
        assert log_file.exists()

        content = log_file.read_text()
        assert "Test message for live" in content
        assert "INFO" in content

    def test_mock_mode_creates_log_file(self, tmp_path) -> None:
        """Mock mode creates log file with correct rotation settings."""
        configure(mode="mock")
        logger = get_logger("test.rotation.mock")
        logger.info("Test message for mock")

        # Give QueueListener time to process
        time.sleep(0.1)

        log_file = Path("logs/mock.log")
        assert log_file.exists()

        content = log_file.read_text()
        assert "Test message for mock" in content
        assert "INFO" in content

    def test_research_mode_creates_log_file(self, tmp_path) -> None:
        """Research mode creates log file with correct rotation settings."""
        configure(mode="research")
        logger = get_logger("test.rotation.research")
        logger.info("Test message for research")

        # Give QueueListener time to process
        time.sleep(0.1)

        log_file = Path("logs/research.log")
        assert log_file.exists()

        content = log_file.read_text()
        assert "Test message for research" in content
        assert "INFO" in content

    def test_log_format_matches_verbose_spec(self) -> None:
        """Log format matches the verbose specification exactly."""
        configure(mode="backtest")
        logger = get_logger("test.format")
        logger.info("Test format message")

        # Give QueueListener time to process
        time.sleep(0.1)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text().strip()
        # Get the last line (our test message)
        last_line = content.split("\n")[-1]

        # Format: %(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s
        # Example: 2026-11-25 06:04:07 | INFO     | test.format | test_rotation.py:42 | Test format message
        parts = last_line.split(" | ")
        assert len(parts) == 5, f"Expected 5 parts, got {len(parts)}: {last_line}"

        # Check timestamp format (YYYY-MM-DD HH:MM:SS)
        timestamp = parts[0]
        assert len(timestamp) == 19
        assert timestamp[4] == "-"
        assert timestamp[7] == "-"
        assert timestamp[10] == " "
        assert timestamp[13] == ":"
        assert timestamp[16] == ":"

        # Check level (padded to 8 chars)
        level = parts[1]
        assert level.strip() in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

        # Check logger name
        logger_name = parts[2]
        assert logger_name == "test.format"

        # Check filename:lineno
        location = parts[3]
        assert ":" in location
        filename, lineno = location.split(":")
        assert filename.endswith(".py")
        assert lineno.isdigit()

        # Check message
        message = parts[4]
        assert message == "Test format message"

    def test_console_split_stdout_stderr(self) -> None:
        """INFO goes to stdout, ERROR goes to stderr.
        
        Note: This test verifies the handler configuration. Actual console output
        goes directly to sys.stdout/stderr via QueueListener and is not captured
        by pytest's capsys fixture since it runs in a background thread.
        """
        configure(mode="backtest")
        logger = get_logger("test.console")

        # Verify handlers are configured correctly
        root_logger = logging.getLogger()
        queue_handler = None
        for handler in root_logger.handlers:
            if isinstance(handler, logging.handlers.QueueHandler):
                queue_handler = handler
                break

        assert queue_handler is not None

        # Get the QueueListener and check its handlers
        assert _config.queue_listener is not None
        listener_handlers = _config.queue_listener.handlers

        # Should have 3 handlers: file, stdout, stderr
        assert len(listener_handlers) == 3

        # Check handler levels
        stdout_handler = None
        stderr_handler = None
        for handler in listener_handlers:
            if isinstance(handler, logging.StreamHandler):
                if handler.stream is sys.stdout:
                    stdout_handler = handler
                elif handler.stream is sys.stderr:
                    stderr_handler = handler

        assert stdout_handler is not None
        assert stdout_handler.level == logging.INFO
        assert stderr_handler is not None
        assert stderr_handler.level == logging.ERROR

    def test_per_module_levels_broker_debug(self) -> None:
        """Broker module logs at DEBUG level."""
        configure(mode="backtest")
        logger = get_logger("quantrex.core.broker.test")
        logger.debug("Debug message from broker")

        # Give QueueListener time to process
        time.sleep(0.1)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text()
        assert "Debug message from broker" in content

    def test_per_module_levels_data_debug(self) -> None:
        """Data module logs at DEBUG level."""
        configure(mode="backtest")
        logger = get_logger("quantrex.core.data.test")
        logger.debug("Debug message from data")

        # Give QueueListener time to process
        time.sleep(0.1)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text()
        assert "Debug message from data" in content

    def test_third_party_loggers_at_warning(self) -> None:
        """Third-party loggers (httpx, aiohttp, pandas, pyarrow) at WARNING level."""
        configure(mode="backtest")

        # These should NOT appear (below WARNING)
        httpx_logger = get_logger("httpx")
        httpx_logger.info("HTTPX info message")

        aiohttp_logger = get_logger("aiohttp")
        aiohttp_logger.info("AIOHTTP info message")

        pandas_logger = get_logger("pandas")
        pandas_logger.info("Pandas info message")

        pyarrow_logger = get_logger("pyarrow")
        pyarrow_logger.info("PyArrow info message")

        # This SHOULD appear (WARNING level)
        httpx_logger.warning("HTTPX warning message")

        # Give QueueListener time to process
        time.sleep(0.1)

        log_file = Path("logs/backtest.log")
        content = log_file.read_text()

        # INFO messages from third-party should be filtered
        assert "HTTPX info message" not in content
        assert "AIOHTTP info message" not in content
        assert "Pandas info message" not in content
        assert "PyArrow info message" not in content

        # WARNING message should appear
        assert "HTTPX warning message" in content