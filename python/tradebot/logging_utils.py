"""Lightweight structured logging helpers with secret redaction."""

from __future__ import annotations

import logging
import re
from typing import Any

_SECRET_KEYS = re.compile(
    r"(secret|password|passwd|api[_-]?key|token|authorization|credential)",
    re.IGNORECASE,
)
_REDACTED = "***REDACTED***"


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def redact_mapping(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of *payload* with credential-like keys replaced."""
    redacted: dict[str, Any] = {}
    for key, value in payload.items():
        if _SECRET_KEYS.search(str(key)):
            redacted[key] = _REDACTED
        elif isinstance(value, dict):
            redacted[key] = redact_mapping(value)
        else:
            redacted[key] = value
    return redacted


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    """Emit a single-line structured event. Sensitive keys are redacted."""
    safe = redact_mapping(fields)
    parts = " ".join(f"{k}={safe[k]!r}" for k in sorted(safe))
    logger.info("event=%s %s", event, parts)
