"""Evidence and finding models — every claim must be traceable to a source."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Confidence = Literal["High", "Medium", "Low", "Insufficient evidence"]


class EvidenceItem(BaseModel):
    """A single, attributable piece of evidence collected by a tool."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str
    source: str = Field(description="Integration group, e.g. grafana, github")
    tool_name: str
    timestamp: datetime
    service: str = ""
    description: str = Field(min_length=1)
    raw_reference: str = Field(description="Verbatim excerpt or stable upstream identifier")
    confidence: Confidence = "Medium"
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("description")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("description must not be blank")
        return value


class AgentFinding(BaseModel):
    """Normalised output of a specialist agent."""

    model_config = ConfigDict(extra="forbid")

    agent_name: str
    summary: str
    observations: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    confidence: Confidence = "Insufficient evidence"
    errors: list[str] = Field(default_factory=list)
    status: Literal["completed", "degraded", "skipped", "failed"] = "completed"
    finished_at: datetime | None = None


class RootCauseHypothesis(BaseModel):
    """A hypothesis with both supporting and counter evidence."""

    model_config = ConfigDict(extra="forbid")

    hypothesis: str
    explanation: str
    supporting_evidence: list[str] = Field(default_factory=list)
    counter_evidence: list[str] = Field(default_factory=list)
    confidence: Confidence = "Low"

    @model_validator(mode="after")
    def _must_have_counter_evidence(self) -> "RootCauseHypothesis":
        # Policy: every hypothesis explicitly records counter-evidence; an empty
        # list is replaced with a marker so the record is never silently blank.
        if not self.counter_evidence:
            self.counter_evidence = ["No counter-evidence was identified from the available data."]
        return self


class RemediationRecommendation(BaseModel):
    """A proposed, never auto-executed remediation action."""

    model_config = ConfigDict(extra="forbid")

    id: str = ""
    investigation_id: str = ""
    title: str
    description: str
    risk_level: Literal["low", "medium", "high"] = "medium"
    expected_impact: str = ""
    prerequisites: list[str] = Field(default_factory=list)
    approval_required: bool = True
    auto_execute_allowed: bool = Field(
        default=False,
        description="Always False: no infrastructure-changing operation is auto-executed",
    )
    rollback_plan: list[str] = Field(default_factory=list)
    validation_steps: list[str] = Field(default_factory=list)
    status: Literal["proposed", "awaiting_approval", "approved", "rejected"] = "proposed"

    @field_validator("auto_execute_allowed")
    @classmethod
    def _never_auto_execute(cls, value: bool) -> bool:
        if value:
            raise ValueError("remediation actions must never be auto-executed")
        return False


class TimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp: datetime
    title: str
    description: str = ""
    source: str = ""
    evidence_id: str | None = None
    severity: Literal["info", "warning", "critical"] = "info"
