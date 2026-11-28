"""Typed LangGraph state for an investigation."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def _max_progress(left: float, right: float) -> float:
    """Concurrent specialists may all report progress; keep the furthest."""
    return max(float(left), float(right))


class InvestigationState(TypedDict, total=False):
    # Inputs
    investigation_id: str
    incident_description: str
    affected_service: str
    repository: str
    severity: str
    time_range: dict[str, Any]
    prompt: str

    # Planning and capability state
    affected_services: list[str]
    investigation_plan: dict[str, Any]
    tool_availability: dict[str, Any]
    tool_specs: dict[str, Any]

    # Specialist findings (validated against AgentFinding before rendering)
    metrics_findings: dict[str, Any]
    logs_findings: dict[str, Any]
    tracing_findings: dict[str, Any]
    github_findings: dict[str, Any]

    # Correlation and output
    incident_timeline: Annotated[list[dict[str, Any]], operator.add]
    root_cause_hypotheses: list[dict[str, Any]]
    confidence: str
    analysis_summary: str
    analysis_notes: dict[str, Any]
    remediation_recommendations: list[dict[str, Any]]
    evidence: Annotated[list[dict[str, Any]], operator.add]
    errors: Annotated[list[str], operator.add]
    execution_status: str
    execution_trace: Annotated[list[dict[str, Any]], operator.add]
    report: dict[str, Any]
    progress: Annotated[float, _max_progress]
    current_agent: str
    retry_counts: dict[str, int]
    step_count: int
    cancel_requested: bool


def initial_state(**values: Any) -> InvestigationState:
    """Build a state with all accumulators and counters initialised."""
    defaults: dict[str, Any] = {
        "evidence": [],
        "errors": [],
        "incident_timeline": [],
        "execution_trace": [],
        "root_cause_hypotheses": [],
        "remediation_recommendations": [],
        "retry_counts": {},
        "step_count": 0,
        "progress": 0.0,
        "execution_status": "queued",
        "cancel_requested": False,
        "time_range": {},
        "tool_availability": {},
    }
    defaults.update(values)
    return InvestigationState(**defaults)  # type: ignore[typeddict-item]
