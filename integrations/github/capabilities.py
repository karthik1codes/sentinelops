"""GitHub capability discovery and status reporting."""

from __future__ import annotations

from backend.schemas.investigation import IntegrationState
from integrations.agntid.tool_registry import ToolRegistry

WRITE_VERBS = ("create", "update", "delete", "merge", "push", "write", "approve")


def github_health(registry: ToolRegistry) -> IntegrationState:
    status = registry.group_status("github")
    all_specs = registry.specs("github")
    notes = list(status["notes"])
    if not status["tools_discovered"]:
        notes.append(
            "No GitHub MCP server is mounted in AgntID. GitHub remains disconnected; "
            "no repository data is fabricated."
        )
    else:
        notes.append("GitHub access is read-only; write-capable tools are denied by policy.")
    return IntegrationState(
        name="github",
        state=status["state"],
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
