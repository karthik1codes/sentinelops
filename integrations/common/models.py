"""Transport-neutral result models used by every integration adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ToolDefinition:
    """A tool as discovered from the MCP server (not proof of execution)."""

    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)
    server: str = ""


@dataclass
class ToolInvocationResult:
    """Outcome of one attempted tool invocation through AgntID.

    ``ok`` is True only when AgntID reported a completed execution. It is never
    derived from discovery, presence in a catalogue, or approval status.
    """

    tool_name: str
    ok: bool = False
    is_error: bool = True
    content_text: str = ""
    structured_content: Any = None
    error_code: str | None = None
    error_message: str = ""
    execution_status: str = ""
    correlation_id: str | None = None
    stages: list[dict[str, Any]] = field(default_factory=list)
    task_id: str | None = None
    duration_ms: int = 0
    attempt: int = 1
    timestamp: datetime = field(default_factory=utcnow)

    @property
    def terminal_stage(self) -> str:
        for stage in self.stages:
            if stage.get("status") in {"denied", "failed"}:
                return str(stage.get("step", "unknown"))
        return ""


@dataclass
class CapabilityResult:
    """Result of a high-level capability (e.g. "search dashboards")."""

    status: str  # available | degraded | unavailable
    data: Any = None
    summary: str = ""
    error: str = ""
    evidence: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    tool_name: str = ""
