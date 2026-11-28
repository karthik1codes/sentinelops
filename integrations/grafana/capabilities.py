"""Grafana capabilities routed through AgntID.

Nothing here opens an HTTP connection to Grafana. Every operation verifies the
tool is discovered, operator-approved and read-only, then calls it through the
AgntID client and records whether execution actually succeeded.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Mapping

from backend.core.security import mark_untrusted, redact_secrets
from integrations.agntid.client import AgntIDClient
from integrations.agntid.exceptions import AgntIDError, AgntIDNotConfigured
from integrations.agntid.tool_registry import ToolRegistry
from integrations.common.models import CapabilityResult, ToolInvocationResult

UNVERIFIED = "Tool execution was not confirmed through AgntID."


def _parse_agntid_result(invocation: ToolInvocationResult) -> dict[str, Any]:
    """Extract AgntID's approved-facts envelope from the tool output."""
    payload: dict[str, Any] = {}
    try:
        parsed = json.loads(invocation.content_text)
        if isinstance(parsed, dict):
            payload = parsed
    except (ValueError, TypeError):
        payload = {}
    envelope = payload.get("__agntid_result") or {}
    if not isinstance(envelope, dict):
        envelope = {}
    facts = [str(f) for f in (envelope.get("approved_facts") or []) if str(f).strip()]
    answer = str(envelope.get("answer") or "")
    return {
        "answer": answer,
        "facts": facts,
        "completed_task_ids": envelope.get("completed_task_ids") or [],
        "raw_excerpt": redact_secrets(invocation.content_text, max_length=4000),
        "correlation_id": invocation.correlation_id,
        "execution_status": invocation.execution_status,
        "task_id": invocation.task_id,
    }


def build_evidence(
    *,
    canonical: str,
    service: str,
    data: dict[str, Any],
    investigation_id: str | None,
) -> list[dict[str, Any]]:
    """Create evidence records from confirmed tool output only."""
    items: list[dict[str, Any]] = []
    source = canonical.split(".", 1)[0]
    for index, fact in enumerate(data.get("facts") or []):
        items.append(
            {
                "evidence_id": f"ev-{source}-{index}-{hashlib.sha1(fact.encode()).hexdigest()[:8]}",
                "source": source,
                "tool_name": canonical,
                "timestamp": datetime.now(timezone.utc),
                "service": service,
                "description": fact,
                "raw_reference": mark_untrusted(fact),
                "confidence": "Medium",
                "metadata": {
                    "correlation_id": data.get("correlation_id"),
                    "execution_status": data.get("execution_status"),
                    "agntid_task_id": data.get("task_id"),
                    "investigation_id": investigation_id,
                    "untrusted": True,
                },
            }
        )
    return items


class GrafanaCapabilities:
    """High-level Grafana operations with honest capability reporting."""

    def __init__(
        self,
        client: AgntIDClient,
        registry: ToolRegistry,
        *,
        prompt: str,
        service: str = "the service",
        investigation_id: str | None = None,
    ) -> None:
        self.client = client
        self.registry = registry
        self.prompt = prompt
        self.service = service
        self.investigation_id = investigation_id

    def status(self) -> dict[str, Any]:
        return self.registry.group_status("grafana")

    async def _run(
        self,
        canonical: str,
        arguments: Mapping[str, Any],
        *,
        note: str = "",
    ) -> CapabilityResult:
        eligibility = self.registry.eligibility(canonical)
        if not eligibility.allowed:
            state = "degraded" if eligibility.reason == "TOOL_NOT_APPROVED" else "unavailable"
            return CapabilityResult(
                status=state,
                summary=f"Grafana tool {canonical} cannot be used.",
                error=f"{eligibility.reason}: {note or 'tool is not callable'}",
                notes=eligibility.notes,
                tool_name=canonical,
            )
        try:
            invocation = await self.client.invoke(
                canonical,
                arguments,
                prompt=self.prompt,
                registry=self.registry,
                investigation_id=self.investigation_id,
                service=self.service,
            )
        except AgntIDError as exc:
            return CapabilityResult(
                status="unavailable",
                summary=f"AgntID prevented {canonical} from running.",
                error=redact_secrets(str(exc)),
                tool_name=canonical,
            )
        data = _parse_agntid_result(invocation)
        data["invocation_confirmed"] = invocation.ok
        notes = list(eligibility.notes)
        if note:
            notes.append(note)
        if invocation.ok:
            return CapabilityResult(
                status="available",
                data=data,
                summary=data.get("answer") or f"{canonical} executed through AgntID.",
                evidence=build_evidence(
                    canonical=canonical,
                    service=self.service,
                    data=data,
                    investigation_id=self.investigation_id,
                ),
                notes=notes,
                tool_name=canonical,
            )
        return CapabilityResult(
            status="degraded" if invocation.error_code == "AGNTID_INTERNAL_INVOCATION_ERROR" else "unavailable",
            data=data,
            summary=f"{canonical} did not execute successfully through AgntID.",
            error=f"{invocation.error_code}: {invocation.error_message}",
            notes=notes + [UNVERIFIED],
            tool_name=canonical,
        )

    async def search_dashboards(self, query: str, *, limit: int = 10) -> CapabilityResult:
        return await self._run("grafana.search_dashboards", {"query": query, "limit": limit})

    async def search_folders(self, query: str) -> CapabilityResult:
        return await self._run("grafana.search_folders", {"query": query})

    async def list_datasources(self, *, limit: int = 50) -> CapabilityResult:
        """Known limitation: AgntID currently raises a NoneType callable error.

        The call is still attempted and recorded so the failure is real, not
        assumed. The returned status is `degraded` with the exact error code.
        """
        result = await self._run("grafana.list_datasources", {"limit": limit})
        if result.status == "degraded":
            result.notes.append(
                "AgntID/Grafana datasource invocation defect — no datasource data was returned. "
                "Prometheus and Loki queries must not rely on this tool."
            )
        return result

    async def get_datasource(self, *, uid: str = "", name: str = "") -> CapabilityResult:
        args: dict[str, Any] = {}
        if uid:
            args["uid"] = uid
        if name:
            args["name"] = name
        return await self._run("grafana.get_datasource", args)

    async def query_prometheus(self, query: str, *, datasource_uid: str = "") -> CapabilityResult:
        args: dict[str, Any] = {"query": query}
        if datasource_uid:
            args["datasource_uid"] = datasource_uid
        return await self._run("grafana.query_prometheus", args)

    async def query_loki_logs(self, query: str, *, datasource_uid: str = "") -> CapabilityResult:
        args: dict[str, Any] = {"query": query}
        if datasource_uid:
            args["datasource_uid"] = datasource_uid
        return await self._run("grafana.query_loki_logs", args)
