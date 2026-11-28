"""GitHub Investigation Agent — read-only repository evidence via AgntID."""

from __future__ import annotations

from typing import Any

from backend.core.logging import get_logger, log_event
from integrations.github.client import GitHubClient
from agents._base import evidence_ids, load_prompt, make_finding, observations

logger = get_logger("sentinelops.github_agent")


class GitHubInvestigationAgent:
    name = "github_agent"
    role = "Correlate commits, PRs, issues and CI failures with incidents using read-only tools."
    system_prompt = load_prompt("github_agent")
    tool_allowlist = [
        "github.search_repositories",
        "github.list_commits",
        "github.list_pull_requests",
        "github.list_issues",
        "github.list_workflow_runs",
        "github.search_code",
    ]
    stopping_condition = "Planned read-only repository checks attempted or GitHub unavailable."
    input_schema = "InvestigationState"
    output_schema = "AgentFinding"

    def __init__(self, client: GitHubClient, default_repository: str = "") -> None:
        self.client = client
        self.default_repository = default_repository

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        registry = self.client.registry
        status = registry.group_status("github")
        repo = str(state.get("repository") or self.default_repository or "").strip()
        if not status["tools_discovered"]:
            log_event(logger, "github.skipped", reason="no GitHub tools discovered")
            return make_finding(
                agent_name=self.name,
                summary="GitHub investigation unavailable: no GitHub MCP tools are mounted in AgntID.",
                missing=[
                    "Recent commits, pull requests, issues and workflow runs",
                    "No repository was inspected; no changes are inferred.",
                ],
                errors=status["errors"],
                status="degraded",
            )
        if not repo:
            return make_finding(
                agent_name=self.name,
                summary="GitHub tools are present but no repository was configured for this investigation.",
                missing=["An explicitly configured repository is required before inspection."],
                status="degraded",
            )
        collected: list[str] = []
        evidence: list[str] = []
        errors: list[str] = []
        checks = [
            ("commits", lambda: self.client.list_commits(repo)),
            ("pull_requests", lambda: self.client.list_pull_requests(repo)),
            ("issues", lambda: self.client.list_issues(repo)),
            ("workflow_runs", lambda: self.client.list_workflow_runs(repo)),
        ]
        for label, check in checks:
            result = await check()
            if result.status == "available":
                collected.extend(observations(result, label))
                evidence.extend(evidence_ids(result))
            else:
                errors.append(f"{label}: {result.error or result.status}")
        return make_finding(
            agent_name=self.name,
            summary=(
                f"{len(evidence)} GitHub evidence items collected from {repo}."
                if evidence
                else "No confirmed GitHub activity was returned."
            ),
            observations_list=collected,
            evidence=evidence,
            missing=[] if evidence else ["No confirmed repository events were returned."],
            errors=errors,
            confidence="Medium" if evidence else "Insufficient evidence",
            status="completed" if evidence else "degraded",
        )
