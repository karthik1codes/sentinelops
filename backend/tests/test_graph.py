"""LangGraph workflow tests."""

from __future__ import annotations

from typing import Any

import pytest

from agents.graph import GraphRuntime, build_investigation_graph
from agents.state import initial_state
from integrations.agntid.tool_registry import ToolRegistry


@pytest.mark.asyncio
async def test_graph_compiles_and_produces_honest_report() -> None:
    events: list[dict[str, Any]] = []

    async def sink(event: dict[str, Any]) -> None:
        events.append(event)

    runtime = GraphRuntime(registry=ToolRegistry.from_yaml(), event_sink=sink)
    graph = build_investigation_graph(runtime)
    result = await graph.ainvoke(
        initial_state(
            investigation_id="test-investigation",
            incident_description="Elevated API error rate after deployment",
            affected_service="api",
            severity="high",
            prompt="Elevated API error rate after deployment",
            affected_services=["api"],
        ),
        config={"recursion_limit": 40},
    )
    assert result["execution_status"] == "completed"
    assert result["progress"] == 1.0
    assert result["evidence"] == []
    assert result["confidence"] == "Insufficient evidence"
    assert result["report"]["limitations"]
    assert result["report"]["remediation_plan"]
    assert {e["event_type"] for e in events} >= {"started", "agent_started", "agent_finished", "completed"}
    for key in ("metrics_findings", "logs_findings", "tracing_findings", "github_findings"):
        assert result[key]["supporting_evidence"] == []


@pytest.mark.asyncio
async def test_cancellation_skips_specialists() -> None:
    runtime = GraphRuntime(
        registry=ToolRegistry.from_yaml(),
        is_cancelled=lambda: True,
    )
    graph = build_investigation_graph(runtime)
    result = await graph.ainvoke(
        initial_state(
            investigation_id="cancelled",
            incident_description="Investigate something unusual",
            affected_service="api",
            prompt="Investigate something unusual",
            affected_services=["api"],
        ),
        config={"recursion_limit": 40},
    )
    assert result["execution_status"] == "completed"
    assert result["metrics_findings"]["status"] == "skipped"
