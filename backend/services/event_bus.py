"""In-process event bus for live investigation progress (SSE)."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

from backend.core.logging import get_logger

logger = get_logger("sentinelops.events")


class InvestigationEventBus:
    """Fan-out of progress events to any number of SSE subscribers."""

    def __init__(self, heartbeat_seconds: float = 15.0) -> None:
        self._queues: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
        self._history: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.heartbeat_seconds = heartbeat_seconds

    async def publish(self, investigation_id: str, event: dict[str, Any]) -> None:
        payload = dict(event)
        payload.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        self._history[investigation_id].append(payload)
        for queue in list(self._queues.get(investigation_id, [])):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:  # pragma: no cover - unbounded in practice
                logger.warning("Dropped progress event for slow subscriber")

    def history(self, investigation_id: str) -> list[dict[str, Any]]:
        return list(self._history.get(investigation_id, []))

    async def subscribe(self, investigation_id: str) -> AsyncGenerator[dict[str, Any], None]:
        """Yield live events; emit a heartbeat when the stream is idle."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._queues[investigation_id].append(queue)
        try:
            for event in self.history(investigation_id):
                yield event
            while True:
                try:
                    yield await asyncio.wait_for(queue.get(), timeout=self.heartbeat_seconds)
                except asyncio.TimeoutError:
                    yield {
                        "investigation_id": investigation_id,
                        "event_type": "heartbeat",
                        "agent": None,
                        "message": "Investigation stream is alive.",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "payload": {},
                    }
        finally:
            if queue in self._queues.get(investigation_id, []):
                self._queues[investigation_id].remove(queue)


event_bus = InvestigationEventBus()
