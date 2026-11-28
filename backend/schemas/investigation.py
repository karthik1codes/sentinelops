"""Request/response models for investigations and integrations."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.schemas.evidence import AgentFinding, Confidence, RemediationRecommendation, TimelineEvent


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_description: str = Field(min_length=10, max_length=10000)
    affected_service: str = Field(min_length=1, max_length=200)
    start_time: datetime | None = None
    end_time: datetime | None = None
    severity: Literal["critical", "high", "medium", "low"] = "medium"

    @field_validator("incident_description", "affected_service")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @model_validator(mode="after")
    def _time_order(self) -> "InvestigationRequest":
        if self.start_time and self.end_time and self.end_time < self.start_time:
            raise ValueError("end_time must not precede start_time")
        return self


class InvestigationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    investigation_id: str
    title: str
    incident_description: str
    affected_service: str
    severity: str
    status: str
    execution_status: str
    confidence: str
    current_agent: str | None = None
    progress: float = 0.0
    created_at: datetime
    updated_at: datetime


class InvestigationDetail(InvestigationSummary):
    time_range: dict[str, str | None] = Field(default_factory=dict)
    investigation_plan: dict[str, Any] = Field(default_factory=dict)
    tool_availability: dict[str, Any] = Field(default_factory=dict)
    findings: dict[str, AgentFinding] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    execution_trace: list[dict[str, Any]] = Field(default_factory=list)


class InvestigationCreated(BaseModel):
    investigation_id: str
    status: str
    stream_url: str
    message: str


class ProgressEvent(BaseModel):
    """Server-Sent Event payload for live investigation progress."""

    model_config = ConfigDict(extra="forbid")

    investigation_id: str
    sequence: int
    event_type: Literal[
        "started", "agent_started", "agent_finished", "tool_call", "evidence",
        "error", "warning", "progress", "completed", "cancelled", "heartbeat",
    ]
    agent: str | None = None
    message: str
    timestamp: datetime
    payload: dict[str, Any] = Field(default_factory=dict)


class AgentDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    display_name: str
    responsibility: str
    status: Literal["idle", "running", "completed", "degraded", "failed"] = "idle"
    current_task: str | None = None
    last_execution: datetime | None = None
    tools_available: list[str] = Field(default_factory=list)
    tool_allowlist: list[str] = Field(default_factory=list)
    findings: str | None = None
    errors: list[str] = Field(default_factory=list)
    stopping_condition: str = ""


class IntegrationState(BaseModel):
    """Discovery, approval and invocation are tracked independently."""

    model_config = ConfigDict(extra="forbid")

    name: str
    state: Literal["connected", "degraded", "disconnected"] = "disconnected"
    transport: str = ""
    discovered: bool = False
    approved: bool = False
    invocation_confirmed: bool = False
    tools_discovered: list[str] = Field(default_factory=list)
    tools_approved: list[str] = Field(default_factory=list)
    tools_invocation_confirmed: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    checked_at: datetime | None = None


class IntegrationsStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agntid: IntegrationState
    grafana: IntegrationState
    github: IntegrationState
    daytona: IntegrationState
    capabilities: dict[str, IntegrationState] = Field(default_factory=dict)
    generated_at: datetime
