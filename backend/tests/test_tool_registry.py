"""Tool registry: discovery, approval and invocation are independent facts."""

from __future__ import annotations

import pytest

from integrations.agntid.exceptions import AgntIDNotConfigured
from integrations.agntid.tool_registry import ToolRegistry
from integrations.common.models import ToolInvocationResult


def test_discovery_is_not_approval_or_invocation() -> None:
    registry = ToolRegistry.from_yaml(approved_names=[])
    matched = registry.register_discovered(["grafana_search_dashboards"])
    assert matched == ["grafana.search_dashboards"]
    status = registry.status("grafana.search_dashboards")
    assert status.discovered is True
    assert status.approved is False
    assert status.invocation_confirmed is False
    assert registry.eligibility("grafana.search_dashboards").reason == "TOOL_NOT_APPROVED"


def test_approval_then_confirmed_invocation() -> None:
    registry = ToolRegistry.from_yaml(approved_names=["grafana.search_dashboards"])
    registry.register_discovered(["grafana_search_dashboards"])
    assert registry.eligibility("grafana.search_dashboards").allowed is True
    registry.record_invocation(
        "grafana.search_dashboards",
        ToolInvocationResult(tool_name="grafana.search_dashboards", ok=True, is_error=False),
    )
    assert registry.status("grafana.search_dashboards").invocation_confirmed is True
    assert registry.group_status("grafana")["state"] == "connected"


def test_failed_invocation_stays_degraded() -> None:
    registry = ToolRegistry.from_yaml(approved_names=["grafana.list_datasources"])
    registry.register_discovered(["grafana_list_datasources"])
    registry.record_invocation(
        "grafana.list_datasources",
        ToolInvocationResult(
            tool_name="grafana.list_datasources",
            ok=False,
            error_code="AGNTID_INTERNAL_INVOCATION_ERROR",
            error_message="NoneType callable",
        ),
    )
    group = registry.group_status("grafana")
    assert group["state"] == "degraded"
    assert group["tools_invocation_confirmed"] == []
    assert registry.status("grafana.list_datasources").invocation_confirmed is False


def test_write_tool_is_never_approved() -> None:
    from integrations.agntid.tool_registry import ToolSpec

    registry = ToolRegistry(
        [
            ToolSpec(
                canonical="github.merge_pull_request",
                mcp_name="github_merge_pull_request",
                group="github",
                capability="pull_requests",
                read_only=False,
            )
        ],
        approved_names=["github.merge_pull_request"],
    )
    registry.register_discovered(["github_merge_pull_request"])
    assert registry.eligibility("github.merge_pull_request").reason == "WRITE_TOOL_DENIED"
    with pytest.raises(AgntIDNotConfigured):
        registry.require_eligible("github.merge_pull_request")


def test_intent_template_keeps_trusted_prompt() -> None:
    registry = ToolRegistry.from_yaml()
    spec = registry.specs()[0]
    text = spec.intent("Investigate a checkout incident", service="checkout", query="api")
    assert "Investigate a checkout incident" in text
    assert spec.mcp_name in text
