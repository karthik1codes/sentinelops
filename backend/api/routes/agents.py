"""Agent catalogue and live status."""

from __future__ import annotations

from pathlib import Path

import yaml
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import require_principal
from backend.database.session import get_db
from backend.schemas.investigation import AgentDescriptor
from backend.services.integration_service import get_registry

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])
CONFIG = Path(__file__).resolve().parents[3] / "configs" / "agents.yaml"


@router.get("")
async def list_agents(
    _principal=Depends(require_principal),
    db: Session = Depends(get_db),
) -> list[dict]:
    """List the seven agents with their real tool availability and last run."""
    data = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}
    registry = get_registry()
    descriptors: list[dict] = []
    for item in data.get("agents", []):
        from backend.database.base import AgentFindingRecord

        last = db.scalar(
            select(AgentFindingRecord)
            .where(AgentFindingRecord.agent_name == item["name"])
            .order_by(AgentFindingRecord.created_at.desc())
        )
        status = "idle"
        if last is not None:
            status = {
                "completed": "completed",
                "degraded": "degraded",
                "failed": "failed",
                "skipped": "idle",
            }.get(last.status, "idle")
        available: list[str] = []
        for tool in item.get("tool_allowlist", []):
            if tool in registry._specs:
                s = registry.status(tool)
                if s.discovered and s.approved:
                    available.append(tool)
        descriptors.append(
            AgentDescriptor(
                name=item["name"],
                display_name=item["display_name"],
                responsibility=item["responsibility"],
                status=status,  # type: ignore[arg-type]
                current_task=None,
                last_execution=last.created_at if last else None,
                tools_available=available,
                tool_allowlist=list(item.get("tool_allowlist", [])),
                findings=last.summary if last else None,
                errors=(last.payload or {}).get("errors", []) if last else [],
                stopping_condition=item.get("stopping_condition", ""),
            ).model_dump(mode="json")
        )
    return descriptors
