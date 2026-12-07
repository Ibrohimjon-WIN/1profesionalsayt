"""Structured logging setup that never leaks secrets."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler

from app.core.paths import ensure_runtime_directories

_SECRET_PATTERNS = [
    re.compile(r"(bot\d+:[A-Za-z0-9_-]{20,})"),
    re.compile(r"(sk-[A-Za-z0-9_-]{16,})"),
    re.compile(r"(Bearer\s+[A-Za-z0-9._-]{16,})", re.IGNORECASE),
]


class SecretRedactingFilter(logging.Filter):
    """Redact API keys and bot tokens from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            msg = record.msg
            for pattern in _SECRET_PATTERNS:
                msg = pattern.sub("[REDACTED]", msg)
            record.msg = msg
        return True


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure console and rotating file logging."""
    dirs = ensure_runtime_directories()
    log_file = dirs["logs"] / "argon_agent.log"

    root_logger = logging.getLogger("argon")
    if root_logger.handlers:
        return root_logger

    root_logger.setLevel(level)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    redact_filter = SecretRedactingFilter()

    file_handler = RotatingFileHandler(
        log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redact_filter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redact_filter)

    root_logger.addHandler(file_handler)
    root_logger.addHandler(stream_handler)
    return root_logger
