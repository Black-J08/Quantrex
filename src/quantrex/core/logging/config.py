"""Logging configuration dictionary for Quantrex.

This module provides the base logging configuration as a Python dictionary,
which is used by logging.config.dictConfig(). This approach ensures the
configuration is always available when the package is installed, without
relying on external JSON files.
"""

from __future__ import annotations

LOGGING_CONFIG: dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        }
    },
    "handlers": {
        "console_stdout": {
            "class": "logging.StreamHandler",
            "level": "INFO",
            "formatter": "verbose",
            "stream": "ext://sys.stdout",
        },
        "console_stderr": {
            "class": "logging.StreamHandler",
            "level": "ERROR",
            "formatter": "verbose",
            "stream": "ext://sys.stderr",
        },
    },
    "loggers": {
        "quantrex.core.broker": {
            "level": "DEBUG",
            "propagate": True,
        },
        "quantrex.core.data": {
            "level": "DEBUG",
            "propagate": True,
        },
        "quantrex.engine": {
            "level": "INFO",
            "propagate": True,
        },
        "quantrex.kernel": {
            "level": "INFO",
            "propagate": True,
        },
        "httpx": {
            "level": "WARNING",
            "propagate": True,
        },
        "aiohttp": {
            "level": "WARNING",
            "propagate": True,
        },
        "pandas": {
            "level": "WARNING",
            "propagate": True,
        },
        "pyarrow": {
            "level": "WARNING",
            "propagate": True,
        },
    },
    "root": {
        "level": "DEBUG",
        "handlers": [],
    },
}