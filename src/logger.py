"""
Structured logging setup with automatic secret redaction.

Any token-like substring (sk-..., EAA..., AC..., or a JWT-shaped triple)
is replaced with '***' before the log record is written. This keeps the
log files safe to share for debugging.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from loguru import logger

from src.config import settings


_REDACT_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{10,}"),         # Anthropic / OpenAI
    re.compile(r"EAA[A-Za-z0-9]{20,}"),            # Meta / Facebook
    re.compile(r"AC[a-f0-9]{32}"),                 # Twilio SID (technically not secret but redact anyway)
    re.compile(r"[a-f0-9]{32,}"),                  # generic long hex (auth tokens)
    re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"),  # JWT
]


def _redact(message: str) -> str:
    for pat in _REDACT_PATTERNS:
        message = pat.sub("***", message)
    return message


def _format(record: dict) -> str:
    record["message"] = _redact(record["message"])
    return (
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> "
        "<level>{level: <7}</level> "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> "
        "{message}\n"
    )


def setup_logging() -> None:
    """Install handlers. Idempotent."""
    logger.remove()
    logger.add(sys.stderr, format=_format, level=settings.log_level, colorize=True)

    logs_dir = Path("logs")
    logs_dir.mkdir(exist_ok=True)
    logger.add(
        logs_dir / "agent_{time:YYYY-MM-DD}.log",
        format=_format,
        level=settings.log_level,
        rotation="00:00",
        retention="14 days",
        compression="gz",
        enqueue=True,
    )


__all__ = ["logger", "setup_logging"]
