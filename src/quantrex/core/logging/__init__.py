"""Logging facade for Quantrex.

Provides a centralized logging configuration and logger factory so all
modules use consistent formatting, levels, and lazy %-formatting per
the project's logging standards in AGENTS.md.
"""

from __future__ import annotations

import atexit
import logging
import logging.config
import logging.handlers
import queue
import sys
from pathlib import Path
from typing import Literal

from .config import LOGGING_CONFIG

__all__ = ["configure", "get_logger", "reset", "shutdown"]

_DEFAULT_LEVEL = logging.INFO


class _LoggingConfig:
    """Internal logging configuration state."""

    def __init__(self) -> None:
        self.configured = False
        self.queue_listener: logging.handlers.QueueListener | None = None
        self.log_queue: queue.Queue | None = None
        self.mode: str | None = None


_config = _LoggingConfig()


def _load_base_config(config_path: Path | str | None = None) -> dict:
    """Load base logging configuration.

    Args:
        config_path: Optional path to custom logging config JSON file.
                     If provided, loads from file; otherwise uses built-in config.

    Returns:
        Logging configuration dictionary.
    """
    if config_path:
        import json

        path = Path(config_path)
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    return LOGGING_CONFIG


def _create_file_handler(mode: str) -> logging.handlers.TimedRotatingFileHandler:
    """Create mode-specific rotating file handler."""
    log_dir = Path(__file__).parent.parent.parent.parent.parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = log_dir / f"{mode}.log"

    # Backtest/Research: retain forever (backupCount=0)
    # Mock/Live: retain 30 days (backupCount=30)
    if mode in ("backtest", "research"):
        backup_count = 0
    else:
        backup_count = 30

    handler = logging.handlers.TimedRotatingFileHandler(
        filename=str(log_file),
        when="midnight",
        interval=1,
        backupCount=backup_count,
        encoding="utf-8",
        delay=True,
        utc=True,
    )
    handler.setLevel(logging.DEBUG)
    # Apply the same verbose formatter as console handlers
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    return handler


def _setup_queue_listener(
    file_handler: logging.Handler,
    stdout_handler: logging.Handler | None,
    stderr_handler: logging.Handler | None,
) -> tuple[queue.Queue, logging.handlers.QueueListener]:
    """Set up QueueHandler and QueueListener for async logging."""
    log_queue: queue.Queue = queue.Queue(-1)  # unbounded

    queue_handler = logging.handlers.QueueHandler(log_queue)
    root_logger = logging.getLogger()
    root_logger.addHandler(queue_handler)

    handlers: list[logging.Handler] = [file_handler]
    if stdout_handler is not None:
        handlers.append(stdout_handler)
    if stderr_handler is not None:
        handlers.append(stderr_handler)

    listener = logging.handlers.QueueListener(
        log_queue,
        *handlers,
        respect_handler_level=True,
    )
    listener.start()

    return log_queue, listener


def configure(
    mode: Literal["backtest", "research", "mock", "live"],
    level: int | None = None,
    config_path: Path | str | None = None,
) -> None:
    """Configure the root logger for the Quantrex framework.

    Call this once at application startup. Safe to call multiple times —
    subsequent calls will reset and reconfigure.

    Args:
        mode: Execution mode - determines log file and retention policy.
              "backtest"/"research": daily rotation, retain forever.
              "mock"/"live": daily rotation, retain 30 days.
        level: Optional global log level override (default: from config).
        config_path: Optional path to custom logging config JSON.

    Raises:
        ValueError: If mode is not one of the valid modes.
    """
    # Validate mode at runtime
    valid_modes = ("backtest", "research", "mock", "live")
    if mode not in valid_modes:
        raise ValueError(f"Invalid mode: {mode}. Must be one of {valid_modes}")

    # Reset if already configured (idempotent with reconfiguration)
    if _config.configured:
        reset()

    # Load base configuration
    config = _load_base_config(config_path)

    # Apply global level override if provided
    if level is not None:
        config["root"]["level"] = level

    # Create mode-specific file handler
    file_handler = _create_file_handler(mode)

    # Apply dictConfig (this sets up formatters, console handlers, loggers)
    logging.config.dictConfig(config)

    # Get the console handlers that were created by dictConfig
    root_logger = logging.getLogger()
    stdout_handler = None
    stderr_handler = None
    for handler in root_logger.handlers[:]:  # Copy list since we'll modify it
        if isinstance(handler, logging.StreamHandler):
            if handler.stream is sys.stdout:
                stdout_handler = handler
            elif handler.stream is sys.stderr:
                stderr_handler = handler

    # Remove the console handlers from root - they'll be managed by QueueListener
    if stdout_handler:
        root_logger.removeHandler(stdout_handler)
    if stderr_handler:
        root_logger.removeHandler(stderr_handler)

    # Debug: ensure we found both handlers
    if stdout_handler is None or stderr_handler is None:
        # Fallback: create them manually if dictConfig didn't create them properly
        if stdout_handler is None:
            stdout_handler = logging.StreamHandler(sys.stdout)
            stdout_handler.setLevel(logging.INFO)
            stdout_handler.setFormatter(logging.Formatter(
                fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            ))
        if stderr_handler is None:
            stderr_handler = logging.StreamHandler(sys.stderr)
            stderr_handler.setLevel(logging.ERROR)
            stderr_handler.setFormatter(logging.Formatter(
                fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            ))

    # Set up QueueHandler + QueueListener for async logging
    log_queue, listener = _setup_queue_listener(
        file_handler, stdout_handler, stderr_handler
    )

    # Store state
    _config.configured = True
    _config.queue_listener = listener
    _config.log_queue = log_queue
    _config.mode = mode

    # Register shutdown on exit
    atexit.register(shutdown)


def get_logger(name: str) -> logging.Logger:
    """Return a logger for the given module name.

    Modules should call ``get_logger(__name__)`` instead of
    ``logging.getLogger(__name__)`` so that logging configuration
    remains centralized behind this facade.

    Args:
        name: Logger name, typically ``__name__`` of the calling module.

    Returns:
        A configured :class:`logging.Logger` instance.
    """
    return logging.getLogger(name)


def shutdown() -> None:
    """Shut down the logging system gracefully.

    Stops the QueueListener, processes remaining queued records,
    and closes all handlers. Safe to call multiple times.
    """
    if _config.queue_listener is not None:
        _config.queue_listener.stop()
        _config.queue_listener = None

    if _config.log_queue is not None:
        _config.log_queue = None

    # Close all handlers on root logger
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        handler.close()
        root_logger.removeHandler(handler)

    _config.configured = False
    _config.mode = None


def reset() -> None:
    """Reset logging configuration completely.

    Calls shutdown() and clears all state, allowing reconfiguration.
    Useful for testing.
    """
    shutdown()
    _config.configured = False
    _config.mode = None
