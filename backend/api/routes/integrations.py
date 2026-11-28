"""Integration status endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.core.config import Settings, get_settings
from backend.core.security import require_principal
from backend.services.integration_service import integration_status

router = APIRouter(prefix="/api/v1/integrations", tags=["integrations"])


@router.get("/status")
async def get_integrations_status(
    _principal=Depends(require_principal),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Return honest three-state integration status.

    Discovery, approval and invocation are reported separately.
    """
    status = await integration_status(settings)
    return status.model_dump(mode="json")
