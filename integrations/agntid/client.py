"""AgntID MCP client adapter (Streamable HTTP / JSON-RPC).

Verified against the installed ``mcp`` 1.26 client library and the live
customer-hosted AgntID runtime. Every tool call goes through this adapter;
agents never contact Grafana or GitHub directly.

The runtime requires an AgntID task context for protected tools: open a task
with a precise, user-derived intent, pass ``agntid_task_id`` on the call, then
close the task. Discovery, approval and invocation are tracked separately.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from contextlib import AsyncExitStack
from typing import Any, Callable, Iterable, Mapping

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.core.config import Settings, get_settings
from backend.core.logging import get_logger, log_event
from backend.core.security import redact_secrets
from integrations.agntid.exceptions import (
    AgntIDInvalidArguments,
    AgntIDNotConfigured,
    AgntIDTimeout,
    AgntIDToolNotFound,
    AgntIDUnavailable,
)
from integrations.agntid.tool_registry import ToolRegistry, ToolSpec
from integrations.common.models import ToolDefinition, ToolInvocationResult

logger = get_logger("sentinelops.agntid")

_ERROR_PREFIX = re.compile(r"^Error executing tool\s+\S+:\s*(.*)$", re.DOTALL)
_INTERNAL_CALLABLE_ERROR = "'NoneType' object is not callable"
_NON_RETRYABLE_ERRORS = {
    "AGNTID_INTERNAL_INVOCATION_ERROR",
    "POLICY_DENIED",
    "TOOL_NOT_APPROVED",
    "TOOL_NOT_DISCOVERED",
    "WRITE_TOOL_DENIED",
    "INVALID_ARGUMENTS",
}


def _extract_payload(text: str) -> dict[str, Any] | None:
    """Parse an AgntID text content block into its JSON envelope."""
    match = _ERROR_PREFIX.match(text.strip())
    candidate = match.group(1) if match else text.strip()
    try:
        parsed = json.loads(candidate)
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def classify_error(text: str, *, is_error: bool) -> tuple[str | None, str, str, str, list[dict[str, Any]]]:
    """Map AgntID's textual error envelope to structured fields.

    Returns ``(error_code, message, execution_status, correlation_id, stages)``.
    """
    payload = _extract_payload(text) or {}
    stages: list[dict[str, Any]] = []
    flow: dict[str, Any] = {}
    if payload is not None:
        flow_value = payload.get("__agntid_execution_flow")
        if isinstance(flow_value, dict):
            flow = flow_value
            raw_steps = flow.get("steps") or []
            stages = [s for s in raw_steps if isinstance(s, dict)]

    correlation_id = str(flow.get("correlation_id")) if flow.get("correlation_id") else None
    status = str(flow.get("final_outcome") or flow.get("status") or "")

    if not is_error:
        return None, "", status or "completed", correlation_id or "", stages

    if "timed out" in text.lower() or "timeout" in text.lower():
        return (
            "AGNTID_RUNTIME_TIMEOUT",
            "AgntID's internal runtime/intent engine timed out before the tool "
            "could be evaluated. No upstream operation was confirmed.",
            status or "timeout",
            correlation_id or "",
            stages,
        )

    if _INTERNAL_CALLABLE_ERROR in text:
        # Observed live: failure happens before guardrail/intent/policy stages —
        # an AgntID tool-adapter defect, not a SentinelOps argument problem.
        return (
            "AGNTID_INTERNAL_INVOCATION_ERROR",
            "AgntID tool adapter raised 'NoneType' object is not callable. "
            "The operation did not reach the upstream MCP server.",
            status or "adapter_error",
            correlation_id or "",
            stages,
        )

    code = str(flow.get("error_code") or payload.get("error_code") or "")
    message = str(
        payload.get("__agntid_error")
        or flow.get("client_message")
        or flow.get("terminal_reason")
        or "AgntID rejected or failed the tool call."
    )
    if code == "TASK_CONTEXT_MISSING":
        message = "AgntID requires an open task (agntid_task_id) for this tool."
    if not code:
        if "denied" in message.lower() or "low confidence" in message.lower():
            code = "POLICY_DENIED"
        elif payload is None:
            code = "UPSTREAM_TOOL_ERROR"
        else:
            code = "AGNTID_TOOL_ERROR"
    return code, message, status or "denied", correlation_id or "", stages


class AgntIDClient:
    """Async MCP client bound to the AgntID runtime.

    Use as ``async with AgntIDClient(settings) as client:`` so the HTTP/MCP
    session lifecycle is managed correctly.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        registry: ToolRegistry | None = None,
        audit_sink: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.registry = registry
        self.audit_sink = audit_sink
        self._stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None
        self._tools: dict[str, ToolDefinition] = {}
        self._lock = asyncio.Lock()

    # -- lifecycle ---------------------------------------------------------
    async def __aenter__(self) -> "AgntIDClient":
        await self.connect()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.close()

    @property
    def connected(self) -> bool:
        return self._session is not None

    async def connect(self) -> None:
        """Open the Streamable HTTP transport and initialise the MCP session."""
        if self._session is not None:
            return
        stack = AsyncExitStack()
        try:
            timeout = httpx.Timeout(
                self.settings.agntid_timeout_seconds,
                read=max(self.settings.agntid_timeout_seconds, 60.0),
            )
            http_client = await stack.enter_async_context(
                httpx.AsyncClient(timeout=timeout, follow_redirects=True)
            )
            read_stream, write_stream, _ = await stack.enter_async_context(
                streamable_http_client(
                    self.settings.agntid_mcp_url, http_client=http_client
                )
            )
            session = await stack.enter_async_context(ClientSession(read_stream, write_stream))
            await session.initialize()
        except Exception as exc:  # noqa: BLE001
            await stack.aclose()
            raise AgntIDUnavailable(
                f"Could not connect to AgntID at {self.settings.agntid_mcp_url}: "
                f"{redact_secrets(f'{type(exc).__name__}: {exc}')}"
            ) from exc
        self._stack = stack
        self._session = session
        log_event(logger, "agntid.connected", url=self.settings.agntid_mcp_url)

    async def close(self) -> None:
        """Close the MCP session and HTTP client."""
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
            self._session = None
            self._tools.clear()

    # -- discovery ---------------------------------------------------------
    async def list_tools(self, *, refresh: bool = False) -> list[ToolDefinition]:
        """Discover tools exposed by the runtime. Not proof of invocability."""
        if self._session is None:
            await self.connect()
        if self._tools and not refresh:
            return list(self._tools.values())
        assert self._session is not None
        try:
            response = await asyncio.wait_for(
                self._session.list_tools(), timeout=self.settings.agntid_timeout_seconds
            )
        except asyncio.TimeoutError as exc:
            raise AgntIDTimeout("AgntID tool discovery timed out") from exc
        self._tools = {
            tool.name: ToolDefinition(
                name=tool.name,
                description=tool.description or "",
                input_schema=dict(tool.inputSchema or {}),
                server=tool.name.split("_", 1)[0] if "_" in tool.name else "",
            )
            for tool in response.tools
        }
        log_event(logger, "agntid.tools_discovered", count=len(self._tools))
        if self.registry is not None:
            self.registry.register_discovered(self._tools.keys())
        return list(self._tools.values())

    async def discover(self, *, refresh: bool = False) -> dict[str, ToolDefinition]:
        """Discover tools and return them keyed by name."""
        await self.list_tools(refresh=refresh)
        return dict(self._tools)

    def schema_for(self, name: str) -> dict[str, Any] | None:
        definition = self._tools.get(name)
        return definition.input_schema if definition else None

    # -- low-level invocation ---------------------------------------------
    def _validate_arguments(self, name: str, arguments: Mapping[str, Any]) -> None:
        if not isinstance(arguments, dict):
            raise AgntIDInvalidArguments("Tool arguments must be a JSON object")
        schema = self.schema_for(name)
        if not schema:
            return  # schema unavailable: rely on AgntID validation (fail closed there)
        required = schema.get("required") or []
        missing = [key for key in required if key not in arguments]
        if missing:
            raise AgntIDInvalidArguments(
                f"Missing required tool arguments: {', '.join(str(m) for m in missing)}"
            )

    async def call_tool(self, name: str, arguments: Mapping[str, Any] | None = None) -> ToolInvocationResult:
        """Execute one tool call and return a structured, redacted result.

        Tool-level failures are returned, not raised, so callers can degrade
        gracefully and report the exact failure. Transport failures are raised.
        """
        if self._session is None:
            await self.connect()
        if not self._tools:
            await self.list_tools()
        assert self._session is not None
        args = dict(arguments or {})
        self._validate_arguments(name, args)
        started = time.perf_counter()
        try:
            async with self._lock:
                response = await asyncio.wait_for(
                    self._session.call_tool(name, args, read_timeout_seconds=None),
                    timeout=self.settings.agntid_timeout_seconds,
                )
        except asyncio.TimeoutError as exc:
            raise AgntIDTimeout(f"AgntID tool '{name}' timed out") from exc
        except AgntIDInvalidArguments:
            raise
        except Exception as exc:  # noqa: BLE001 - transport-level failure
            raise AgntIDUnavailable(
                f"AgntID transport failed for '{name}': {redact_secrets(str(exc))}"
            ) from exc

        duration_ms = int((time.perf_counter() - started) * 1000)
        text = "\n".join(
            getattr(block, "text", "") or ""
            for block in (response.content or [])
            if getattr(block, "type", "text") == "text"
        )
        safe_text = redact_secrets(text, max_length=20000)
        code, message, status, correlation_id, stages = classify_error(
            text, is_error=bool(response.isError)
        )
        flow_payload = _extract_payload(text) or {}
        is_ok = not response.isError and status.lower() not in {"denied", "failed", "error"}
        result = ToolInvocationResult(
            tool_name=name,
            ok=is_ok,
            is_error=bool(response.isError),
            content_text=safe_text,
            structured_content=response.structuredContent,
            error_code=code,
            error_message=message,
            execution_status=status,
            correlation_id=correlation_id,
            stages=stages,
            duration_ms=duration_ms,
        )
        log_event(
            logger,
            "agntid.tool_invocation",
            tool=name,
            outcome="success" if is_ok else "failure",
            error_code=code or "-",
            correlation_id=correlation_id or "-",
            duration_ms=duration_ms,
            arguments=redact_secrets(args, max_length=500),
            result_summary=redact_secrets(
                json.dumps(flow_payload.get("__agntid_result", {}), default=str),
                max_length=500,
            ),
        )
        return result

    # -- task context ------------------------------------------------------
    async def open_task(self, prompt: str, *, actor: str = "sentinelops") -> str:
        """Open an AgntID task and return its id.

        The prompt must express the trusted user's intent and name the tool;
        AgntID's intent engine denies vague task contexts (fail-closed).
        """
        await self.list_tools()
        if "agntid_task_open" not in self._tools:
            raise AgntIDToolNotFound("AgntID task-open tool is not available")
        task_id = f"task-{uuid.uuid4().hex[:12]}"
        result = await self.call_tool(
            "agntid_task_open",
            {
                "task_id": task_id,
                "agent_id": actor,
                "user_id": "sentinelops-user",
                "prompt": prompt,
                "execution_context": {"source": "sentinelops", "read_only": True},
            },
        )
        if not result.ok:
            raise AgntIDNotConfigured(
                f"Could not open AgntID task ({result.error_code}): {result.error_message}"
            )
        return task_id

    async def close_task(self, task_id: str) -> None:
        """Close a task in a best-effort way; never mask a tool error."""
        try:
            await self.call_tool("agntid_task_close", {"task_id": task_id})
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "agntid.task_close_failed", task_id=task_id, error=str(exc))

    # -- high-level invocation ---------------------------------------------
    async def invoke(
        self,
        canonical_name: str,
        arguments: Mapping[str, Any],
        *,
        prompt: str,
        registry: ToolRegistry | None = None,
        investigation_id: str | None = None,
        service: str = "the service",
        actor: str = "sentinelops",
        audit_sink: Callable[[dict[str, Any]], Any] | None = None,
    ) -> ToolInvocationResult:
        """Execute an approved tool through AgntID with bounded retries.

        The tool must be discovered, operator-approved and read-only. A task is
        opened for every attempt and always closed. Invocation metadata is
        logged and can be persisted through ``audit_sink``.
        """
        registry = registry or self.registry
        # Discovery must happen before eligibility is evaluated: a fresh client
        # cannot otherwise know whether an approved tool is actually exposed.
        await self.list_tools()
        spec: ToolSpec | None = None
        if registry is not None:
            spec = registry.require_eligible(canonical_name)
        mcp_name = spec.mcp_name if spec else canonical_name
        if mcp_name not in self._tools:
            raise AgntIDToolNotFound(f"Tool '{mcp_name}' was not discovered by AgntID")

        intent = spec.intent(prompt, service=service, **arguments) if spec else prompt
        attempts = max(0, self.settings.agntid_max_retries) + 1
        last_result: ToolInvocationResult | None = None
        for attempt in range(1, attempts + 1):
            task_id = await self.open_task(intent, actor=actor)
            call_args = dict(arguments)
            if not mcp_name.startswith("agntid_"):
                call_args["agntid_task_id"] = task_id
            try:
                result = await self.call_tool(mcp_name, call_args)
            finally:
                await self.close_task(task_id)
            result.task_id = task_id
            result.attempt = attempt
            if registry is not None:
                registry.record_invocation(canonical_name, result)
            if self.audit_sink is not None:
                self._emit_audit(canonical_name, result, investigation_id, call_args)
            if audit_sink is not None:
                audit_sink(self._audit_record(canonical_name, result, investigation_id, call_args))
            last_result = result
            if result.ok:
                return result
            if result.error_code in _NON_RETRYABLE_ERRORS:
                break
        assert last_result is not None
        return last_result

    def _audit_record(
        self,
        canonical_name: str,
        result: ToolInvocationResult,
        investigation_id: str | None,
        arguments: Mapping[str, Any],
    ) -> dict[str, Any]:
        return {
            "investigation_id": investigation_id,
            "tool_name": canonical_name,
            "server": canonical_name.split(".", 1)[0],
            "outcome": "success" if result.ok else "failure",
            "error_code": result.error_code,
            "correlation_id": result.correlation_id,
            "duration_ms": result.duration_ms,
            "request_redacted": {
                str(key): redact_secrets(value, max_length=500) for key, value in dict(arguments).items()
            },
            "response_summary": redact_secrets(
                result.error_message or result.content_text, max_length=500
            ),
            "timestamp": result.timestamp,
        }

    def _emit_audit(self, *args: Any) -> None:
        assert self.audit_sink is not None
        self.audit_sink(self._audit_record(*args))
