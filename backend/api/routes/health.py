"""Public health endpoint."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter

from backend import __version__
from backend.core.config import Settings, get_settings
from backend.database.base import InvestigationRecord
from backend.database.session import get_db
from sqlalchemy import select, func
from fastapi import Depends
from sqlalchemy.orm import Session

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict:
    """Liveness plus non-secret deployment facts. No auth required."""
    database = "connected"
    investigations = 0
    try:
        investigations = int(db.scalar(select(func.count()).select_from(InvestigationRecord)) or 0)
    except Exception:  # noqa: BLE001
        database = "disconnected"
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": __version__,
        "environment": settings.app_env,
        "database": database,
        "investigations": investigations,
        "agntid_mcp_url_configured": bool(settings.agntid_mcp_url),
        "llm_configured": settings.llm_configured,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
