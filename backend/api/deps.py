"""FastAPI dependency providers."""

from __future__ import annotations

from fastapi import Depends

from backend.core.config import Settings, get_settings
from backend.services.investigation_service import InvestigationService

_service: InvestigationService | None = None


def get_investigation_service(settings: Settings = Depends(get_settings)) -> InvestigationService:
    """Process-wide investigation service (keeps background task registry)."""
    global _service
    if _service is None:
        _service = InvestigationService(settings)
    return _service


def reset_service() -> None:
    global _service
    _service = None
