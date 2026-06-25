"""Structured logging setup.

Plan §9/§11 require auditable, structured logs. We use structlog so every event is
a typed key/value record that a warehouse can ingest later without reparsing text.
"""

from __future__ import annotations

import logging
import sys
from typing import cast

import structlog

_configured = False


def configure_logging(level: str = "INFO") -> None:
    global _configured
    if _configured:
        return

    logging.basicConfig(format="%(message)s", stream=sys.stderr, level=level.upper())

    # Quiet third-party per-request logging so endpoints/URLs (which may embed
    # resource names) never leak into command output. Our own structured logs
    # carry what we actually want to record.
    for noisy in ("httpx", "httpcore", "openai", "azure"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(level.upper())
        ),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )
    _configured = True


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return cast(structlog.stdlib.BoundLogger, structlog.get_logger(name))
