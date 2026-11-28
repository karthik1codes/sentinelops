"""Runtime health checks for the AgntID deployment."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx

from backend.core.config import Settings, get_settings
from backend.core.security import redact_secrets


@dataclass
class RuntimeHealth:
    """Result of an HTTP health probe against the AgntID runtime."""

    reachable: bool = False
    ready: bool = False
    state: str = "unknown"
    mcp_enabled: bool = False
    mcp_ready: bool = False
    tool_count: int = 0
    mounted_servers: list[str] = field(default_factory=list)
    error: str | None = None
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def state_label(self) -> str:
        if self.reachable and self.ready and self.mcp_ready:
            return "connected"
        if self.reachable:
            return "degraded"
        return "disconnected"


async def check_runtime_health(
    settings: Settings | None = None,
    *,
    timeout_seconds: float | None = None,
) -> RuntimeHealth:
    """GET the runtime readiness endpoint without exposing credentials.

    A healthy readiness response only reports the MCP process and mounted
    servers. It does not certify that any individual tool can be invoked.
    """
    settings = settings or get_settings()
    url = settings.agntid_runtime_url.rstrip("/") + "/ready"
    timeout = timeout_seconds or min(10.0, settings.agntid_timeout_seconds)
    result = RuntimeHealth()
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url)
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:  # noqa: BLE001 - network errors vary by transport
        result.error = redact_secrets(f"{type(exc).__name__}: {exc}")
        return result

    result.reachable = True
    result.ready = str(payload.get("status", "")).lower() == "ready"
    result.state = str(payload.get("status", "unknown"))
    mcp = payload.get("mcp") or {}
    result.mcp_enabled = bool(mcp.get("enabled"))
    result.mcp_ready = bool(mcp.get("ready"))
    result.tool_count = int(mcp.get("tool_count") or 0)
    result.mounted_servers = [str(s) for s in (mcp.get("mounted_servers") or [])]
    return result
