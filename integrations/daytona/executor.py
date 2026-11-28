"""Allowlisted, auditable diagnostic command execution.

Agents never receive arbitrary shell access. Only the exact commands below can
run, with fixed arguments, bounded timeouts and no injected credentials.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from integrations.daytona.client import DaytonaResult, DaytonaSandboxClient

ALLOWED_COMMANDS: dict[str, tuple[str, ...]] = {
    "python_version": ("python", "--version"),
    "kernel_info": ("uname", "-a"),
    "disk_usage": ("df", "-h"),
    "uptime": ("uptime",),
    "memory_info": ("free", "-m"),
}


@dataclass
class ExecutionResult:
    status: str  # available | unavailable | denied | degraded
    command_id: str
    argv: list[str]
    output: str = ""
    error: str = ""
    duration_ms: int = 0
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class SafeDiagnosticExecutor:
    """Runs only explicitly allowlisted diagnostics in an isolated sandbox."""

    def __init__(
        self,
        client: DaytonaSandboxClient | None = None,
        *,
        audit_sink: Callable[[dict[str, Any]], Any] | None = None,
        timeout_seconds: int = 20,
    ) -> None:
        self.client = client or DaytonaSandboxClient()
        self.audit_sink = audit_sink
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def validate(command_id: str) -> tuple[bool, str]:
        """Validate a command identifier. No user-supplied argv is accepted."""
        if command_id not in ALLOWED_COMMANDS:
            return False, f"Command '{command_id}' is not on the diagnostic allowlist."
        argv = ALLOWED_COMMANDS[command_id]
        if any(any(char in part for char in ";&|`$<>\\") for part in argv):
            return False, "Command contains shell metacharacters and was denied."
        return True, ""

    async def run(self, command_id: str) -> ExecutionResult:
        valid, reason = self.validate(command_id)
        argv = list(ALLOWED_COMMANDS.get(command_id, ()))
        if not valid:
            result = ExecutionResult(status="denied", command_id=command_id, argv=argv, error=reason)
            self._audit(result)
            return result
        if not self.client.available:
            result = ExecutionResult(
                status="unavailable",
                command_id=command_id,
                argv=argv,
                error=self.client.status_note,
            )
            self._audit(result)
            return result
        loop = asyncio.get_running_loop()
        started = loop.time()
        workspace = await self.client.create_workspace()
        try:
            execution = await asyncio.wait_for(
                self.client.run_command(workspace, argv, timeout_seconds=self.timeout_seconds),
                timeout=self.timeout_seconds + 5,
            )
        except asyncio.TimeoutError:
            execution = DaytonaResult(status="degraded", error="Sandbox command timed out.")
        finally:
            await self.client.destroy_workspace(workspace)
        result = ExecutionResult(
            status=execution.status,
            command_id=command_id,
            argv=argv,
            output=execution.output,
            error=execution.error,
            duration_ms=int((loop.time() - started) * 1000),
        )
        self._audit(result)
        return result

    def _audit(self, result: ExecutionResult) -> None:
        if self.audit_sink is None:
            return
        self.audit_sink(
            {
                "event": "daytona.command",
                "command_id": result.command_id,
                "argv": result.argv,
                "status": result.status,
                "duration_ms": result.duration_ms,
                "timestamp": result.timestamp,
            }
        )
