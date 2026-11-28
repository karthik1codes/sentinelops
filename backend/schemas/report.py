"""Final incident report schema."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.evidence import (
    AgentFinding,
    EvidenceItem,
    RemediationRecommendation,
    RootCauseHypothesis,
    TimelineEvent,
)


class IncidentReport(BaseModel):
    """Evidence-backed investigation report returned to the frontend."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    title: str
    severity: str
    summary: str
    affected_services: list[str] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    metrics: AgentFinding | None = None
    logs: AgentFinding | None = None
    traces: AgentFinding | None = None
    github_changes: AgentFinding | None = None
    root_cause_hypotheses: list[RootCauseHypothesis] = Field(default_factory=list)
    confidence: str = "Insufficient evidence"
    remediation_plan: list[RemediationRecommendation] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    created_at: datetime


class ReportEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    investigation_id: str
    report: IncidentReport | None = None
    status: str
    generated_at: datetime
