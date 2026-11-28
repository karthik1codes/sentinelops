"""Metrics Investigation Agent — Prometheus through approved Grafana tools."""

from __future__ import annotations

from typing import Any

from backend.core.logging import get_logger, log_event
from integrations.common.models import CapabilityResult
from integrations.grafana.capabilities import GrafanaCapabilities
from agents._base import evidence_ids, load_prompt, make_finding, observations

logger = get_logger("sentinelops.metrics_agent")


def build_promql(services: list[str]) -> list[tuple[str, str]]:
    """Build read-only PromQL expressions derived from the affected services."""
    service = services[0] if services else "unknown"
    return [
        ("cpu_utilisation", f'rate(container_cpu_usage_seconds_total{{service="{service}"}}[5m])'),
        ("memory_usage", f'process_resident_memory_bytes{{service="{service}"}}'),
        ("disk_usage", f'node_filesystem_avail_bytes{{service="{service}"}}'),
        ("request_rate", f'rate(http_requests_total{{service="{service}"}}[5m])'),
        ("error_rate", f'rate(http_requests_total{{service="{service}",status=~"5.."}}[5m])'),
        (
            "latency_p95",
            f'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{{service="{service}"}}[5m])) by (le))',
        ),
    ]


class MetricsInvestigationAgent:
    name = "metrics_agent"
    role = "Investigate Prometheus metrics through approved Grafana MCP tools."
    system_prompt = load_prompt("metrics_agent")
    tool_allowlist = ["grafana.query_prometheus", "grafana.list_datasources"]
    stopping_condition = "All planned metric queries attempted or the relevant tools are unavailable."
    input_schema = "InvestigationState"
    output_schema = "AgentFinding"

    def __init__(self, capabilities: GrafanaCapabilities) -> None:
        self.capabilities = capabilities

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Attempt metric queries; degrade honestly when tools are missing."""
        services = state.get("affected_services") or [state.get("affected_service", "unknown")]
        registry = self.capabilities.registry
        eligible = registry.eligibility("grafana.query_prometheus").allowed
        if not eligible:
            # Attempt the datasource tool once to record a real, specific blocker.
            blocker = await self.capabilities.list_datasources()
            reason = registry.eligibility("grafana.query_prometheus").reason
            log_event(logger, "metrics.tools_unavailable", reason=reason)
            return make_finding(
                agent_name=self.name,
                summary="Metrics investigation incomplete: no approved Prometheus query tool is available.",
                missing=[
                    "Prometheus metric series (CPU, memory, disk, request rate, error rate, latency)",
                    blocker.error or f"grafana.query_prometheus: {reason}",
                ],
                errors=[blocker.error] if blocker.error else [],
                status="degraded",
            )

        collected: list[str] = []
        evidence: list[str] = []
        errors: list[str] = []
        for label, query in build_promql(services):
            result: CapabilityResult = await self.capabilities.query_prometheus(query)
            if result.status == "available":
                collected.extend(observations(result, label))
                evidence.extend(evidence_ids(result))
            else:
                errors.append(f"{label}: {result.error or result.status}")
        confidence = "Medium" if evidence else "Insufficient evidence"
        log_event(logger, "metrics.finished", observations=len(collected), evidence=len(evidence))
        return make_finding(
            agent_name=self.name,
            summary=(
                f"{len(evidence)} metric evidence items collected from approved Prometheus queries."
                if evidence
                else "Prometheus queries produced no confirmed evidence."
            ),
            observations_list=collected,
            evidence=evidence,
            missing=[] if evidence else ["No metric values were returned by confirmed queries."],
            errors=errors,
            confidence=confidence,
            status="completed" if evidence else "degraded",
        )
