"""Live integration status with discovery/approval/invocation separated."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.core.config import Settings, get_settings
from backend.core.logging import get_logger, log_event
from backend.core.security import redact_secrets
from backend.schemas.investigation import IntegrationState, IntegrationsStatus
from integrations.agntid.client import AgntIDClient
from integrations.agntid.exceptions import AgntIDError
from integrations.agntid.health import check_runtime_health
from integrations.agntid.tool_registry import ToolRegistry
from integrations.daytona.client import DaytonaSandboxClient
from integrations.github.capabilities import github_health
from integrations.grafana.capabilities import GrafanaCapabilities
from integrations.grafana.health import capability_health, grafana_health

logger = get_logger("sentinelops.integrations")

_registry: ToolRegistry | None = None


def get_registry(settings: Settings | None = None) -> ToolRegistry:
    """Process-wide registry so confirmed invocations survive between requests."""
    global _registry
    settings = settings or get_settings()
    if _registry is None:
        _registry = ToolRegistry.from_yaml(approved_names=settings.approved_tool_names)
    return _registry


def reset_registry() -> None:
    global _registry
    _registry = None


async def integration_status(settings: Settings | None = None) -> IntegrationsStatus:
    """Probe the runtime and build an honest three-state status report."""
    settings = settings or get_settings()
    registry = get_registry(settings)
    health = await check_runtime_health(settings)
    discovery_error: str | None = health.error
    tool_names: list[str] = []
    if health.mcp_ready:
        client = AgntIDClient(settings, registry=registry)
        try:
            await client.connect()
            tool_names = [tool.name for tool in await client.list_tools()]
        except AgntIDError as exc:
            discovery_error = redact_secrets(str(exc))
            log_event(logger, "integrations.discovery_failed", error=discovery_error)
        finally:
            await client.close()

    agntid_state = "connected" if health.mcp_ready and not discovery_error else (
        "degraded" if health.reachable else "disconnected"
    )
    agntid = IntegrationState(
        name="agntid",
        state=agntid_state,
        transport="Streamable HTTP MCP",
        discovered=bool(registry.specs() and any(
            registry.status(s.canonical).discovered for s in registry.specs()
        )),
        approved=any(registry.status(s.canonical).approved for s in registry.specs()),
        invocation_confirmed=any(
            registry.status(s.canonical).invocation_confirmed for s in registry.specs()
        ),
        tools_discovered=tool_names,
        errors=[error for error in (discovery_error,) if error],
        notes=[
            "All MCP calls are routed through AgntID. Discovery and approval do not "
            "prove that a tool can be invoked."
        ],
        checked_at=datetime.now(timezone.utc),
    )
    grafana = grafana_health(registry)
    github = github_health(registry)

    daytona_client = DaytonaSandboxClient(settings)
    daytona_state = "connected" if daytona_client.available else "disconnected"
    daytona = IntegrationState(
        name="daytona",
        state=daytona_state,
        transport="Daytona SDK (optional)",
        invocation_confirmed=False,
        notes=[daytona_client.status_note, "No sandbox command is run by a status check."],
        checked_at=datetime.now(timezone.utc),
    )

    capabilities: dict[str, IntegrationState] = {}
    for name, info in capability_health(registry).items():
        capabilities[name] = IntegrationState(
            name=name,
            state="connected" if info["invocation_confirmed"] else (
                "degraded" if info["discovered"] else "disconnected"
            ),
            transport="AgntID MCP",
            discovered=bool(info["discovered"]),
            approved=bool(info["approved"]),
            invocation_confirmed=bool(info["invocation_confirmed"]),
            notes=[f"tool: {info['tool']}"] + ([str(info["error"])] if info["error"] else []),
            checked_at=datetime.now(timezone.utc),
        )
    return IntegrationsStatus(
        agntid=agntid,
        grafana=grafana,
        github=github,
        daytona=daytona,
        capabilities=capabilities,
        generated_at=datetime.now(timezone.utc),
    )

