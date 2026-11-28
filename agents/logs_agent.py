"""Logs Investigation Agent — Loki through approved Grafana MCP tools."""

from __future__ import annotations

from typing import Any

from backend.core.logging import get_logger, log_event
from integrations.common.models import CapabilityResult
from integrations.grafana.capabilities import GrafanaCapabilities
from agents._base import evidence_ids, load_prompt, make_finding, observations

logger = get_logger("sentinelops.logs_agent")


def build_logql(services: list[str]) -> list[tuple[str, str]]:
    service = services[0] if services else "unknown"
    return [
        ("errors", f'{{service="{service}"}} |= "error"'),
        ("exceptions", f'{{service="{service}"}} |= "exception"'),
        ("stack_traces", f'{{service="{service}"}} |= "Traceback"'),
        ("all_logs", f'{{service="{service}"}}'),
    ]


class LogsInvestigationAgent:
    name = "logs_agent"
    role = "Investigate Loki application logs through approved Grafana MCP tools."
    system_prompt = load_prompt("logs_agent")
    tool_allowlist = ["grafana.query_loki_logs", "grafana.list_datasources"]
    stopping_condition = "All planned log queries attempted or the relevant tools are unavailable."
    input_schema = "InvestigationState"
    output_schema = "AgentFinding"

    def __init__(self, capabilities: GrafanaCapabilities) -> None:
        self.capabilities = capabilities

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        services = state.get("affected_services") or [state.get("affected_service", "unknown")]
        registry = self.capabilities.registry
        if not registry.eligibility("grafana.query_loki_logs").allowed:
            blocker = await self.capabilities.list_datasources()
            reason = registry.eligibility("grafana.query_loki_logs").reason
            log_event(logger, "logs.tools_unavailable", reason=reason)
            return make_finding(
                agent_name=self.name,
                summary="Logs investigation incomplete: no approved Loki query tool is available.",
                missing=[
                    "Application log entries (errors, exceptions, stack traces)",
                    "Absence of returned logs is not proof that no errors occurred.",
                    blocker.error or f"grafana.query_loki_logs: {reason}",
                ],
                errors=[blocker.error] if blocker.error else [],
                status="degraded",
            )

        collected: list[str] = []
        evidence: list[str] = []
        errors: list[str] = []
        for label, query in build_logql(services):
            result: CapabilityResult = await self.capabilities.query_loki_logs(query)
            if result.status == "available":
                collected.extend(observations(result, label))
                evidence.extend(evidence_ids(result))
            else:
                errors.append(f"{label}: {result.error or result.status}")
        log_event(logger, "logs.finished", observations=len(collected), evidence=len(evidence))
        return make_finding(
            agent_name=self.name,
            summary=(
                f"{len(evidence)} log evidence items collected from approved Loki queries."
                if evidence
                else "Loki queries produced no confirmed log entries."
            ),
            observations_list=collected,
            evidence=evidence,
            missing=[] if evidence else ["No log entries were returned by confirmed queries."],
            errors=errors,
            confidence="Medium" if evidence else "Insufficient evidence",
            status="completed" if evidence else "degraded",
        )
