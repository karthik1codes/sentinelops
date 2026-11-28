"""Grafana integration health assembled from AgntID tool status."""

from __future__ import annotations

from typing import Any

from backend.schemas.investigation import IntegrationState
from integrations.agntid.tool_registry import ToolRegistry


def grafana_health(registry: ToolRegistry) -> IntegrationState:
    """Report Grafana status with discovery/approval/invocation separated.

    A successful MCP handshake is not presented as proof that Grafana tools
    work: state is `connected` only after an actual invocation succeeds.
    """
    status = registry.group_status("grafana")
    state = status["state"]
    notes = list(status["notes"])
    if "grafana.search_dashboards" in status["tools_invocation_confirmed"]:
        notes.append("Dashboard search invocation confirmed through AgntID.")
    state_model = IntegrationState(
        name="grafana",
        state=state,
        transport="AgntID MCP",
        discovered=bool(status["tools_discovered"]),
        approved=bool(status["tools_approved"]),
        invocation_confirmed=bool(status["tools_invocation_confirmed"]),
        tools_discovered=status["tools_discovered"],
        tools_approved=status["tools_approved"],
        tools_invocation_confirmed=status["tools_invocation_confirmed"],
        errors=status["errors"],
        notes=notes,
    )
    return state_model


def capability_health(registry: ToolRegistry) -> dict[str, dict[str, Any]]:
    """Per-capability status for Prometheus, Loki, Tempo and dashboards."""
    result: dict[str, dict[str, Any]] = {}
    for spec in registry.specs("grafana"):
        s = registry.status(spec.canonical)
        entry = {
            "tool": spec.canonical,
            "discovered": s.discovered,
            "approved": s.approved,
            "invocation_confirmed": s.invocation_confirmed,
            "error": s.last_error,
        }
        current = result.get(spec.capability)
        # Keep the strongest evidence for a capability: confirmed invocation
        # beats approval, which beats mere discovery.
        rank = lambda value: (  # noqa: E731
            2 if value["invocation_confirmed"] else 1 if (value["approved"] and value["discovered"]) else 0
        )
        if current is None or rank(entry) > rank(current):
            result[spec.capability] = entry
    return result
