"""Unit tests for every specialist agent (isolated, mocked capabilities)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from agents.github_agent import GitHubInvestigationAgent
from agents.incident_analyst import IncidentAnalysisAgent
from agents.logs_agent import LogsInvestigationAgent
from agents.metrics_agent import MetricsInvestigationAgent
from agents.remediation_agent import RemediationPlanningAgent
from agents.tracing_agent import TracingInvestigationAgent
from integrations.agntid.tool_registry import ToolRegistry
from integrations.common.models import CapabilityResult
from backend.services.llm import LLMService

EVIDENCE = {
    "evidence_id": "ev-grafana-0-abcd1234",
    "source": "grafana",
    "tool_name": "grafana.query_prometheus",
    "timestamp": datetime.now(timezone.utc),
    "service": "api",
    "description": "Error rate increased to 8% at 10:02 UTC.",
    "raw_reference": "Error rate increased to 8% at 10:02 UTC.",
    "confidence": "Medium",
    "metadata": {},
}


def available(data_facts: list[str]) -> CapabilityResult:
    return CapabilityResult(
        status="available",
        data={"facts": data_facts, "answer": "confirmed", "invocation_confirmed": True},
        evidence=[dict(EVIDENCE)],
    )


class StubGrafana:
    def __init__(self, registry: ToolRegistry, *, available_result: bool = False) -> None:
        self.registry = registry
        self.available_result = available_result

    async def query_prometheus(self, _query: str) -> CapabilityResult:
        return available(["Error rate increased to 8% at 10:02 UTC."]) if self.available_result else CapabilityResult(status="unavailable", error="TOOL_NOT_DISCOVERED")

    async def query_loki_logs(self, _query: str) -> CapabilityResult:
        return available(["Repeated NullPointerException at 10:01 UTC."]) if self.available_result else CapabilityResult(status="unavailable", error="TOOL_NOT_DISCOVERED")

    async def list_datasources(self) -> CapabilityResult:
        return CapabilityResult(
            status="degraded",
            error="AGNTID_INTERNAL_INVOCATION_ERROR: NoneType callable",
        )


def test_orchestrator_parses_and_plans_without_inventing_evidence() -> None:
    from datetime import datetime, timezone

    from agents.orchestrator import SREOrchestrator
    from backend.schemas.investigation import InvestigationRequest

    orchestrator = SREOrchestrator()
    parsed = orchestrator.parse_incident(
        InvestigationRequest(
            incident_description="High error rate in the checkout API",
            affected_service="checkout-api",
            start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
    )
    assert "checkout-api" in parsed["affected_services"]
    assert parsed["time_range"]["start_time"] is not None
    plan = orchestrator.create_plan({"metrics": False, "logs": True}, parsed["affected_services"])
    assert plan["bounded"] is True
    assert len(plan["steps"]) == 7
    assert any("unavailable" in step["intent"] for step in plan["steps"])


@pytest.mark.asyncio
async def test_metrics_agent_uses_real_facts_only() -> None:
    registry = ToolRegistry.from_yaml(approved_names=["grafana.query_prometheus"])
    registry.register_discovered(["grafana_query_prometheus"])
    agent = MetricsInvestigationAgent(StubGrafana(registry, available_result=True))  # type: ignore[arg-type]
    result = await agent.run({"affected_service": "api", "affected_services": ["api"]})
    assert result["status"] == "completed"
    assert any("Error rate increased" in obs for obs in result["observations"])
    assert set(result["supporting_evidence"]) == {"ev-grafana-0-abcd1234"}


@pytest.mark.asyncio
async def test_metrics_agent_degrades_without_fabricating() -> None:
    registry = ToolRegistry.from_yaml()
    agent = MetricsInvestigationAgent(StubGrafana(registry))  # type: ignore[arg-type]
    result = await agent.run({"affected_service": "api", "affected_services": ["api"]})
    assert result["status"] == "degraded"
    assert result["observations"] == []
    assert any("AGNTID_INTERNAL" in m for m in result["missing_data"])


@pytest.mark.asyncio
async def test_logs_agent_does_not_treat_missing_as_absence_of_errors() -> None:
    registry = ToolRegistry.from_yaml()
    agent = LogsInvestigationAgent(StubGrafana(registry))  # type: ignore[arg-type]
    result = await agent.run({"affected_service": "api", "affected_services": ["api"]})
    assert result["status"] == "degraded"
    assert any("not proof" in m for m in result["missing_data"])


@pytest.mark.asyncio
async def test_tracing_agent_skips_when_tempo_absent() -> None:
    agent = TracingInvestigationAgent(ToolRegistry.from_yaml())
    result = await agent.run({})
    assert result["status"] == "skipped"
    assert agent.tempo_tools() == []


@pytest.mark.asyncio
async def test_github_agent_unavailable_when_no_tools() -> None:
    registry = ToolRegistry.from_yaml()
    stub = type("StubGitHub", (), {"registry": registry})()
    agent = GitHubInvestigationAgent(stub)  # type: ignore[arg-type]
    result = await agent.run({})
    assert result["status"] == "degraded"
    assert result["supporting_evidence"] == []


@pytest.mark.asyncio
async def test_incident_analyst_builds_evidence_backed_hypothesis() -> None:
    finding = {
        "agent_name": "metrics_agent",
        "summary": "ok",
        "observations": ["Error rate increased"],
        "supporting_evidence": ["ev-grafana-0-abcd1234"],
        "missing_data": ["No historical comparison available"],
        "confidence": "Medium",
        "errors": [],
        "status": "completed",
    }
    agent = IncidentAnalysisAgent(LLMService())
    result = await agent.run(
        {
            "metrics_findings": finding,
            "logs_findings": {},
            "tracing_findings": {},
            "github_findings": {},
            "evidence": [EVIDENCE],
        }
    )
    assert result["root_cause_hypotheses"]
    hypothesis = result["root_cause_hypotheses"][0]
    assert hypothesis["supporting_evidence"] == ["ev-grafana-0-abcd1234"]
    assert hypothesis["counter_evidence"]
    assert result["incident_timeline"][0]["evidence_id"] == "ev-grafana-0-abcd1234"


@pytest.mark.asyncio
async def test_incident_analyst_insufficient_evidence() -> None:
    agent = IncidentAnalysisAgent(LLMService())
    result = await agent.run({"evidence": []})
    assert result["confidence"] == "Insufficient evidence"
    assert result["root_cause_hypotheses"] == []


@pytest.mark.asyncio
async def test_remediation_agent_never_executes() -> None:
    agent = RemediationPlanningAgent()
    result = await agent.run({"evidence": [EVIDENCE], "root_cause_hypotheses": []})
    assert result["remediation_recommendations"]
    for recommendation in result["remediation_recommendations"]:
        assert recommendation["approval_required"] is True
        assert recommendation["auto_execute_allowed"] is False
        assert recommendation["rollback_plan"] or recommendation["validation_steps"]
