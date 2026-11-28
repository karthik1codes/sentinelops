"""Read-only GitHub adapter.

The GitHub token is configured on the MCP server, never used by SentinelOps
directly. Write-capable tools are denied by the registry, so every operation
performed here is inspection only.
"""

from __future__ import annotations

from typing import Any, Mapping

from backend.core.security import mark_untrusted, redact_secrets
from integrations.agntid.client import AgntIDClient
from integrations.agntid.exceptions import AgntIDError
from integrations.agntid.tool_registry import ToolRegistry
from integrations.common.models import CapabilityResult
from integrations.grafana.capabilities import _parse_agntid_result, build_evidence


class GitHubClient:
    """Inspect repositories, commits, PRs, issues and CI via AgntID."""

    def __init__(
        self,
        client: AgntIDClient,
        registry: ToolRegistry,
        *,
        prompt: str,
        investigation_id: str | None = None,
    ) -> None:
        self.client = client
        self.registry = registry
        self.prompt = prompt
        self.investigation_id = investigation_id

    async def _run(self, canonical: str, arguments: Mapping[str, Any]) -> CapabilityResult:
        eligibility = self.registry.eligibility(canonical)
        if not eligibility.allowed:
            return CapabilityResult(
                status="unavailable",
                summary=f"GitHub tool {canonical} is not callable.",
                error=eligibility.reason,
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
        if not invocation.ok:
            return CapabilityResult(
                status="degraded",
                summary=f"{canonical} did not execute successfully.",
                error=f"{invocation.error_code}: {invocation.error_message}",
                data=data,
                tool_name=canonical,
            )
        return CapabilityResult(
            status="available",
            data=data,
            summary=data.get("answer") or f"{canonical} executed through AgntID.",
            evidence=build_evidence(
                canonical=canonical,
                service="github",
                data=data,
                investigation_id=self.investigation_id,
            ),
            tool_name=canonical,
        )

    async def search_repositories(self, query: str) -> CapabilityResult:
        return await self._run("github.search_repositories", {"query": query})

    async def list_commits(self, repo: str, *, limit: int = 10) -> CapabilityResult:
        return await self._run("github.list_commits", {"repo": repo, "limit": limit})

    async def list_pull_requests(self, repo: str, *, limit: int = 10) -> CapabilityResult:
        return await self._run("github.list_pull_requests", {"repo": repo, "limit": limit})

    async def list_issues(self, repo: str, *, limit: int = 10) -> CapabilityResult:
        return await self._run("github.list_issues", {"repo": repo, "limit": limit})

    async def list_workflow_runs(self, repo: str, *, limit: int = 10) -> CapabilityResult:
        return await self._run("github.list_workflow_runs", {"repo": repo, "limit": limit})

    async def search_code(self, query: str, *, repo: str = "") -> CapabilityResult:
        args: dict[str, Any] = {"query": query}
        if repo:
            args["repo"] = repo
        return await self._run("github.search_code", args)

    @staticmethod
    def wrap_untrusted(text: str) -> str:
        """Explicitly mark retrieved GitHub content as untrusted evidence."""
        return mark_untrusted(redact_secrets(text, max_length=4000))
