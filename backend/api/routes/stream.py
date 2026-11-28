"""Server-Sent Events stream for live investigation progress."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from backend.core.config import Settings, get_settings
from backend.services.event_bus import event_bus

router = APIRouter(prefix="/api/v1/investigations", tags=["streaming"])


def _authorize(api_key: str | None, settings: Settings) -> None:
    """EventSource cannot set headers; a query key is accepted for the demo UI."""
    if not api_key or api_key not in settings.api_key_roles:
        raise HTTPException(
            status_code=401,
            detail={"code": "AUTH_REQUIRED", "message": "A valid api_key query parameter is required."},
        )


@router.get("/{investigation_id}/stream")
async def stream_investigation(
    investigation_id: str,
    api_key: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    _authorize(api_key, settings)

    async def generate():
        async for event in event_bus.subscribe(investigation_id):
            yield f"data: {json.dumps(event, default=str)}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
