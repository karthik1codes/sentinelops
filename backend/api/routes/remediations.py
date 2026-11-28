"""Remediation approval — approval never triggers execution."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.core.security import Principal, audit_log, require_admin
from backend.database.base import RemediationRecord
from backend.database.session import get_db

router = APIRouter(prefix="/api/v1/remediations", tags=["remediations"])


@router.post("/{recommendation_id}/approve")
async def approve_recommendation(
    recommendation_id: str,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Record explicit human approval. No infrastructure operation is executed.

    Execution requires a separate, authorized path implemented with AgntID
    authorization. That path does not exist in this deployment by design.
    """
    record = db.get(RemediationRecord, recommendation_id)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Recommendation not found."})
    if record.auto_execute_allowed:
        # Defence in depth: never allow an auto-executing recommendation.
        raise HTTPException(
            status_code=409,
            detail={"code": "AUTO_EXECUTE_NOT_ALLOWED", "message": "Recommendation is not eligible for approval."},
        )
    record.status = "approved"
    record.approved_by = principal.key_id
    record.approved_at = datetime.now(timezone.utc)
    db.commit()
    audit_log(
        "remediation.approved",
        recommendation_id=recommendation_id,
        principal=principal.key_id,
        executed=False,
    )
    payload = dict(record.payload or {})
    payload.update(
        {
            "id": record.id,
            "status": record.status,
            "approved_by": record.approved_by,
            "approved_at": record.approved_at.isoformat() if record.approved_at else None,
            "approval_required": True,
            "auto_execute_allowed": False,
        }
    )
    return {
        "recommendation": payload,
        "executed": False,
        "message": (
            "Approval recorded only. No change was applied. SentinelOps does not implement "
            "an execution path; applying changes requires a separate authorized workflow."
        ),
    }
