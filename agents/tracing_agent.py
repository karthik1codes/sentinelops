"""Distributed Tracing Agent — Tempo is optional and never invented."""

from __future__ import annotations

from typing import Any

from backend.core.logging import get_logger, log_event
from integrations.agntid.tool_registry import ToolRegistry
from agents._base import load_prompt, make_finding

logger = get_logger("sentinelops.tracing_agent")


class TracingInvestigationAgent:
    name = "tracing_agent"
    role = "Inspect Tempo distributed traces when an approved MCP tool is configured."
    system_prompt = load_prompt("tracing_agent")
    tool_allowlist: list[str] = []
    stopping_condition = "No Tempo tool is exposed, or all available trace queries were attempted."
    optional = True
    input_schema = "InvestigationState"
    output_schema = "AgentFinding"

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def tempo_tools(self) -> list[str]:
        """Discover Tempo tools dynamically; never assume they exist."""
        tools: list[str] = []
        for definition in self.registry.specs():
            name = definition.mcp_name.lower()
            if "tempo" in name or definition.group == "tempo":
                status = self.registry.status(definition.canonical)
                if status.discovered and status.approved:
                    tools.append(definition.canonical)
        return tools

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        tools = self.tempo_tools()
        if not tools:
            log_event(logger, "tracing.skipped", reason="no approved Tempo tool discovered")
            return make_finding(
                agent_name=self.name,
                summary="Distributed tracing skipped: no Tempo tool is exposed by AgntID.",
                missing=[
                    "Distributed traces (slow spans, failed spans, service dependencies, latency bottlenecks)",
                    "Tempo is an optional integration and is not configured in this deployment.",
                ],
                status="skipped",
            )
        # If a future Tempo tool is installed, only its confirmed output is used.
        return make_finding(
            agent_name=self.name,
            summary=f"Tempo tools discovered: {', '.join(tools)}.",
            missing=[
                "No trace query was executed because no Tempo tool implementation is registered "
                "in configs/tools.yaml; discovery alone is not execution."
            ],
            status="degraded",
        )
