"""Declarative base and ORM models.

Tables are created exclusively by Alembic migrations — never at app startup.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class InvestigationRecord(Base):
    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(300), default="Untitled investigation")
    incident_description: Mapped[str] = mapped_column(Text)
    affected_service: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(20), default="medium")
    status: Mapped[str] = mapped_column(String(30), default="pending")
    execution_status: Mapped[str] = mapped_column(String(30), default="queued")
    confidence: Mapped[str] = mapped_column(String(30), default="Insufficient evidence")
    current_agent: Mapped[str | None] = mapped_column(String(100), nullable=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    time_range: Mapped[dict] = mapped_column(JSON, default=dict)
    investigation_plan: Mapped[dict] = mapped_column(JSON, default=dict)
    tool_availability: Mapped[dict] = mapped_column(JSON, default=dict)
    findings: Mapped[dict] = mapped_column(JSON, default=dict)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    evidence: Mapped[list["EvidenceRecord"]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    findings_rows: Mapped[list["AgentFindingRecord"]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    events: Mapped[list["ExecutionEventRecord"]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    remediations: Mapped[list["RemediationRecord"]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )


class EvidenceRecord(Base):
    __tablename__ = "evidence_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str] = mapped_column(String(80))
    tool_name: Mapped[str] = mapped_column(String(120))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    service: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text)
    raw_reference: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(String(30), default="Medium")
    # `metadata` is reserved by SQLAlchemy's Declarative API; map to the DB column name.
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict)

    investigation: Mapped[InvestigationRecord] = relationship(back_populates="evidence")


class AgentFindingRecord(Base):
    __tablename__ = "agent_findings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), index=True
    )
    agent_name: Mapped[str] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(30), default="completed")
    summary: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    investigation: Mapped[InvestigationRecord] = relationship(back_populates="findings_rows")


class ExecutionEventRecord(Base):
    __tablename__ = "execution_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    event_type: Mapped[str] = mapped_column(String(40))
    agent: Mapped[str | None] = mapped_column(String(100), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    investigation: Mapped[InvestigationRecord] = relationship(back_populates="events")


class RemediationRecord(Base):
    __tablename__ = "remediation_recommendations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="proposed")
    auto_execute_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    investigation: Mapped[InvestigationRecord] = relationship(back_populates="remediations")


class ToolExecutionAuditRecord(Base):
    __tablename__ = "tool_execution_audits"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    investigation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    tool_name: Mapped[str] = mapped_column(String(120), index=True)
    server: Mapped[str] = mapped_column(String(80), default="")
    outcome: Mapped[str] = mapped_column(String(40))
    error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    request_redacted: Mapped[dict] = mapped_column(JSON, default=dict)
    response_summary: Mapped[str] = mapped_column(Text, default="")
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
