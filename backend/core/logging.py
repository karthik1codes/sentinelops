"""Structured logging with secret redaction."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

import yaml

from backend.core.config import get_settings
from backend.core.security import redact_secrets

LOGGING_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "logging.yaml"


class RedactingFilter(logging.Filter):
    """Remove authentication secrets from every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "trace_id"):
            record.trace_id = "-"
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {k: redact_secrets(v) for k, v in record.args.items()}
            else:
                record.args = tuple(redact_secrets(a) for a in record.args)
        return True


def configure_logging() -> None:
    """Configure console logging once at application startup."""
    settings = get_settings()
    log_level = settings.log_level.upper()
    try:
        preset = yaml.safe_load(LOGGING_CONFIG.read_text(encoding="utf-8")) or {}
        log_level = str((preset.get("root") or {}).get("level") or log_level).upper()
        for name, options in (preset.get("loggers") or {}).items():
            logging.getLogger(str(name)).setLevel(str(options.get("level", "INFO")).upper())
    except (OSError, ValueError, AttributeError):
        pass  # fall back to environment-derived level
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s [trace=%(trace_id)s] %(message)s"
        )
    )
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(log_level)
    for logger_name in ("httpx", "httpcore", "mcp", "anyio"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)


class TraceIdFilter(logging.Filter):
    """Attach a per-request trace id to log records."""

    def __init__(self, trace_id: str) -> None:
        super().__init__()
        self.trace_id = trace_id

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = self.trace_id
        return True


def get_logger(name: str, trace_id: str | None = None) -> logging.Logger:
    logger = logging.getLogger(name)
    if trace_id:
        if not any(isinstance(f, TraceIdFilter) for f in logger.filters):
            logger.addFilter(TraceIdFilter(trace_id))
    return logger


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    """Log a structured event with redacted fields."""
    safe = {k: redact_secrets(v) for k, v in fields.items()}
    logger.info("event=%s %s", event, safe)
