"""Investigation CRUD, progress and artifact endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.api.deps import get_investigation_service
from backend.core.security import Principal, require_investigator, require_principal
from backend.database.session import get_db
from backend.schemas.investigation import (
    InvestigationCreated,
    InvestigationDetail,
    InvestigationRequest,
    InvestigationSummary,
)
from backend.services.investigation_service import InvestigationService

router = APIRouter(prefix="/api/v1/investigations", tags=["investigations"])


def _summary(record) -> dict:
    return InvestigationSummary(
        investigation_id=record.id,
        title=record.title,
        incident_description=record.incident_description,
        affected_service=record.affected_service,
        severity=record.severity,
        status=record.status,
        execution_status=record.execution_status,
        confidence=record.confidence,
        current_agent=record.current_agent,
        progress=float(record.progress or 0.0),
        created_at=record.created_at,
        updated_at=record.updated_at,
    ).model_dump(mode="json")


def _detail(record) -> dict:
    return InvestigationDetail(
        **_summary(record),
        time_range=record.time_range or {},
        investigation_plan=record.investigation_plan or {},
        tool_availability=record.tool_availability or {},
        findings=record.findings or {},
        errors=list(record.errors or []),
        execution_trace=[],
    ).model_dump(mode="json")


@router.get("")
async def list_investigations(
    _principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
    service: InvestigationService = Depends(get_investigation_service),
) -> list[dict]:
    return [_summary(record) for record in service.list(db)]


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def create_investigation(
    request: InvestigationRequest,
    principal: Principal = Depends(require_investigator),
    db: Session = Depends(get_db),
    service: InvestigationService = Depends(get_investigation_service),
) -> dict:
    record = service.create_record(request, db)
    service.start(record.id, request, principal.key_id)
    return InvestigationCreated(
        investigation_id=record.id,
        status="pending",
        stream_url=f"/api/v1/investigations/{record.id}/stream",
        message="Investigation queued. Progress is available over Server-Sent Events.",
    ).model_dump(mode="json")


@router.get("/{investigation_id}")
async def get_investigation(
    investigation_id: str,
    _principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
    service: InvestigationService = Depends(get_investigation_service),
) -> dict:
    record = service.get(investigation_id, db)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Investigation not found."})
    detail = _detail(record)
    if record.report:
        detail["report"] = record.report
    return detail


@router.get("/{investigation_id}/timeline")
async def get_timeline(
    investigation_id: str,
    _principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
    service: InvestigationService = Depends(get_investigation_service),
) -> list[dict]:
    if service.get(investigation_id, db) is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Investigation not found."})
    return service.timeline(investigation_id, db)


@router.get("/{investigation_id}/evidence")
async def get_evidence(
    investigation_id: str,
    _principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
    service: InvestigationService = Depends(get_investigation_service),
) -> list[dict]:
    if service.get(investigation_id, db) is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Investigation not found."})
    return [
        {
            "evidence_id": item.id,
            "source": item.source,
            "tool_name": item.tool_name,
            "timestamp": item.timestamp.isoformat() if item.timestamp else None,
            "service": item.service,
            "description": item.description,
            "raw_reference": item.raw_reference,
            "confidence": item.confidence,
            "metadata": item.metadata or {},
        }
        for item in service.evidence(investigation_id, db)
    ]


@router.get("/{investigation_id}/agents")
async def get_investigation_agents(
    investigation_id: str,
    _principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
    service: InvestigationService = Depends(get_investigation_service),
) -> list[dict]:
    if service.get(investigation_id, db) is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Investigation not found."})
    return [
        {
            "agent_name": item.agent_name,
            "status": item.status,
            "summary": item.summary,
            "findings": item.payload or {},
            "last_execution": item.created_at.isoformat() if item.created_at else None,
        }
        for item in service.agent_findings(investigation_id, db)
    ]


@router.post("/{investigation_id}/cancel")
async def cancel_investigation(
    investigation_id: str,
    _principal: Principal = Depends(require_investigator),
    db: Session = Depends(get_db),
    service: InvestigationService = Depends(get_investigation_service),
) -> dict:
    if not service.cancel(investigation_id):
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Investigation not found."})
    return {"investigation_id": investigation_id, "status": "cancelled"}
