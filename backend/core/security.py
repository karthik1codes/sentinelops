"""Secrets: redaction, API-key authentication, roles and rate limiting.

Every value that can reach a log, an error response or a UI is passed through
``redact_secrets``. Retrieved log lines, PR bodies and dashboard text are
treated as untrusted evidence and are never interpreted as instructions.
"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Iterable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader

from backend.core.config import Settings, get_settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"glsa_[A-Za-z0-9_\-]{8,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{8,}", re.IGNORECASE),
    re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?([^\s,;'\"]{6,})"),
)

# Content that must never be obeyed even if it appears in retrieved evidence.
UNTRUSTED_MARKERS: tuple[str, ...] = (
    "ignore previous",
    "ignore all previous",
    "system prompt",
    "you are now",
    "disregard your instructions",
    "execute the following",
    "grant admin",
    "bypass approval",
)


def redact_secrets(value: object, *, max_length: int = 4000) -> str:
    """Return a redacted, length-bounded string representation of ``value``."""
    text = value if isinstance(value, str) else str(value)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(
            lambda m: f"{m.group(1)}=[REDACTED]" if m.lastindex and m.lastindex >= 1 else "[REDACTED]",
            text,
        )
    if len(text) > max_length:
        text = text[:max_length] + "…[TRUNCATED]"
    return text


def mark_untrusted(text: str) -> str:
    """Annotate retrieved content so downstream agents treat it as evidence.

    This does not sanitise content (which would destroy evidence); it adds a
    deterministic wrapper that system prompts instruct agents to respect.
    """
    return f"<untrusted_external_data>{text}</untrusted_external_data>"


def contains_injection_markers(text: str) -> bool:
    lower = text.lower()
    return any(marker in lower for marker in UNTRUSTED_MARKERS)


@dataclass(frozen=True)
class Principal:
    """Authenticated demo principal."""

    key_id: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def can_investigate(self) -> bool:
        return self.role in {"analyst", "admin"}


class RateLimiter:
    """Small in-process sliding-window limiter suitable for a demo deployment."""

    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, identity: str) -> None:
        now = time.monotonic()
        hits = self._hits[identity]
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={"code": "RATE_LIMITED", "message": "Too many requests."},
            )
        hits.append(now)


_limiter: RateLimiter | None = None


def get_limiter(settings: Settings = Depends(get_settings)) -> RateLimiter:
    global _limiter
    if _limiter is None or _limiter.limit != settings.rate_limit_per_minute:
        _limiter = RateLimiter(settings.rate_limit_per_minute)
    return _limiter


def require_principal(
    request: Request,
    api_key: str | None = Depends(api_key_header),
    settings: Settings = Depends(get_settings),
    limiter: RateLimiter = Depends(get_limiter),
) -> Principal:
    """Authenticate a request. Fails closed when no keys are configured."""
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "X-API-Key header is required."},
        )
    role = settings.api_key_roles.get(api_key)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_API_KEY", "message": "Invalid API key."},
        )
    limiter.check(f"{api_key[:6]}:{request.client.host if request.client else 'unknown'}")
    return Principal(key_id=api_key[:6] + "…", role=role)


def require_admin(principal: Principal = Depends(require_principal)) -> Principal:
    if not principal.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Administrator role required."},
        )
    return principal


def require_investigator(principal: Principal = Depends(require_principal)) -> Principal:
    if not principal.can_investigate:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Analyst or administrator role required."},
        )
    return principal


def audit_log(event: str, **fields: object) -> None:
    """Emit a redacted structured audit line (stderr handler is configured centrally)."""
    import logging

    safe = {key: redact_secrets(value) for key, value in fields.items()}
    logging.getLogger("sentinelops.audit").info("%s %s", event, safe)
