"""Daytona sandbox adapter with capability detection.

The Daytona SDK is optional. When it is not installed or credentials are
absent the adapter reports `unavailable`; the rest of SentinelOps continues to
work. Method names are detected at runtime from the installed SDK rather than
guessed, and credentials are only passed into the SDK — never into scripts.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from typing import Any

from backend.core.config import Settings, get_settings
from backend.core.logging import get_logger, log_event
from backend.core.security import redact_secrets

logger = get_logger("sentinelops.daytona")


@dataclass
class DaytonaResult:
    status: str  # available | degraded | unavailable | denied
    output: str = ""
    error: str = ""
    workspace_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class DaytonaSandboxClient:
    """Thin, auditable wrapper around whatever Daytona SDK is installed."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._sdk: Any = None
        self._sdk_error: str | None = None
        if self.configured:
            self._load_sdk()

    @property
    def configured(self) -> bool:
        return bool(self.settings.daytona_api_key and self.settings.daytona_api_url)

    def _load_sdk(self) -> None:
        """Import and inspect the installed SDK without assuming an API shape."""
        try:
            import daytona as sdk  # type: ignore[import-not-found]
        except ImportError as exc:
            self._sdk_error = f"Daytona SDK is not installed ({exc})."
            return
        factory = getattr(sdk, "Daytona", None) or getattr(sdk, "DaytonaSDK", None)
        if factory is None:
            self._sdk_error = "Installed daytona package exposes no Daytona factory class."
            return
        self._sdk = {"module": sdk, "factory": factory}
        log_event(logger, "daytona.sdk_detected", version=getattr(sdk, "__version__", "unknown"))

    @property
    def available(self) -> bool:
        return self.configured and self._sdk is not None

    @property
    def status_note(self) -> str:
        if not self.configured:
            return "DAYTONA_API_KEY / DAYTONA_API_URL are not configured."
        return self._sdk_error or "SDK detected."

    def _factory(self) -> Any:
        if not self.available:
            raise RuntimeError(self.status_note)
        assert self._sdk is not None
        factory = self._sdk["factory"]
        try:
            params = inspect.signature(factory).parameters
        except (TypeError, ValueError):
            params = {}
        kwargs: dict[str, Any] = {}
        if "api_key" in params:
            kwargs["api_key"] = self.settings.daytona_api_key
        if "api_url" in params:
            kwargs["api_url"] = self.settings.daytona_api_url
        if "url" in params and "api_url" not in params:
            kwargs["url"] = self.settings.daytona_api_url
        return factory(**kwargs)

    @staticmethod
    async def _maybe_await(value: Any) -> Any:
        if inspect.isawaitable(value):
            return await value
        return value

    async def create_workspace(self, *, name: str = "sentinelops-diagnostic") -> DaytonaResult:
        """Create an isolated sandbox. Returns unavailable when not configured."""
        if not self.available:
            return DaytonaResult(status="unavailable", error=self.status_note)
        try:
            instance = self._factory()
            creator = (
                getattr(instance, "create", None)
                or getattr(instance, "create_sandbox", None)
                or getattr(instance, "create_workspace", None)
            )
            if not callable(creator):
                return DaytonaResult(
                    status="unavailable",
                    error="Installed Daytona SDK has no compatible sandbox creation method.",
                )
            sandbox = await self._maybe_await(creator(name=name))
            workspace_id = str(
                getattr(sandbox, "id", None)
                or getattr(sandbox, "sandbox_id", None)
                or name
            )
            log_event(logger, "daytona.workspace_created", workspace_id=workspace_id)
            return DaytonaResult(
                status="available",
                workspace_id=workspace_id,
                metadata={"sandbox": sandbox},
            )
        except Exception as exc:  # noqa: BLE001
            return DaytonaResult(
                status="degraded", error=redact_secrets(f"{type(exc).__name__}: {exc}")
            )

    async def run_command(
        self,
        workspace: DaytonaResult,
        argv: list[str],
        *,
        timeout_seconds: int = 20,
    ) -> DaytonaResult:
        """Execute a pre-validated allowlisted argv inside the sandbox."""
        if workspace.status != "available":
            return DaytonaResult(status=workspace.status, error=workspace.error)
        sandbox = workspace.metadata.get("sandbox")
        try:
            process = getattr(sandbox, "process", None)
            runner = None
            if process is not None:
                runner = getattr(process, "exec", None) or getattr(process, "run_command", None)
            runner = runner or getattr(sandbox, "exec", None) or getattr(sandbox, "run_command", None)
            if not callable(runner):
                return DaytonaResult(
                    status="unavailable",
                    error="Installed Daytona SDK exposes no compatible command execution method.",
                )
            response = await self._maybe_await(runner(argv, timeout=timeout_seconds))
            output = getattr(response, "output", None)
            if output is None:
                output = getattr(response, "stdout", "")
            error = getattr(response, "error", "") or getattr(response, "stderr", "")
            exit_code = getattr(response, "exit_code", 0)
            status = "available" if not error and int(exit_code or 0) == 0 else "degraded"
            return DaytonaResult(
                status=status,
                output=redact_secrets(str(output), max_length=8000),
                error=redact_secrets(str(error), max_length=2000),
                metadata={"exit_code": exit_code},
            )
        except Exception as exc:  # noqa: BLE001
            return DaytonaResult(
                status="degraded", error=redact_secrets(f"{type(exc).__name__}: {exc}")
            )

    async def destroy_workspace(self, workspace: DaytonaResult) -> None:
        """Best-effort sandbox cleanup; sandbox state is never trusted."""
        sandbox = workspace.metadata.get("sandbox")
        if sandbox is None:
            return
        for name in ("remove", "delete", "stop"):
            method = getattr(sandbox, name, None)
            if callable(method):
                try:
                    await self._maybe_await(method())
                    log_event(logger, "daytona.workspace_destroyed", workspace_id=workspace.workspace_id)
                except Exception as exc:  # noqa: BLE001
                    log_event(logger, "daytona.destroy_failed", error=redact_secrets(str(exc)))
                return
