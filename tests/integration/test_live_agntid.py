"""Live AgntID/Grafana diagnostic tests.

These tests talk to a real customer-hosted runtime when it is reachable.
They NEVER report a skipped or denied call as a success. Set
``SENTINELOPS_LIVE_TESTS=1`` to run them; otherwise they are skipped.
"""

from __future__ import annotations

import os

import pytest

from backend.core.config import Settings
from integrations.agntid import AgntIDClient, ToolRegistry
from integrations.agntid.exceptions import AgntIDError
from integrations.agntid.health import check_runtime_health

LIVE_SETTINGS = Settings(
    agntid_mcp_url="http://localhost:8082/mcp",
    agntid_runtime_url="http://localhost:8080",
    agntid_timeout_seconds=15,
    agntid_max_retries=0,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

APPROVED = {"grafana.search_dashboards", "grafana.list_datasources"}


@pytest.fixture()
async def registry() -> ToolRegistry:
    return ToolRegistry.from_yaml(approved_names=APPROVED)


@pytest.mark.skipif(
    os.getenv("SENTINELOPS_LIVE_TESTS") != "1",
    reason="Set SENTINELOPS_LIVE_TESTS=1 to run live integration tests.",
)
async def test_live_discovery_and_invocation_classification(registry: ToolRegistry) -> None:
    health = await check_runtime_health(LIVE_SETTINGS)
    if not health.reachable:
        pytest.skip("Live AgntID runtime is not reachable.")
    async with AgntIDClient(LIVE_SETTINGS, registry=registry) as client:
        tools = await client.list_tools()
        assert tools, "AgntID returned no tools"
        names = {tool.name for tool in tools}
        registry.register_discovered(names)
        assert "grafana_search_dashboards" in names

        try:
            search = await client.invoke(
                "grafana.search_dashboards",
                {"query": "api", "limit": 2},
                prompt=(
                    "Search Grafana dashboards matching the query 'api' using "
                    "grafana_search_dashboards to investigate elevated API error rate."
                ),
                service="api",
            )
        except AgntIDError as exc:
            pytest.skip(f"Live AgntID transport unavailable/timed out: {exc}")
        if not search.ok:
            assert search.error_code in {
                "POLICY_DENIED",
                "AGNTID_INTERNAL_INVOCATION_ERROR",
                "TOOL_NOT_APPROVED",
                "UPSTREAM_TOOL_ERROR",
                "AGNTID_RUNTIME_TIMEOUT",
                "AGNTID_TOOL_ERROR",
            }
        else:
            assert search.execution_status in {"success", "completed"}

        try:
            datasources = await client.invoke(
                "grafana.list_datasources",
                {"limit": 5},
                prompt="List Grafana datasources to identify Prometheus and Loki sources.",
            )
        except AgntIDError as exc:
            pytest.skip(f"Live AgntID transport unavailable/timed out: {exc}")
        # Confirmed live defect when responsive: AgntID fails before
        # intent/policy stages with AGNTID_INTERNAL_INVOCATION_ERROR.
        # When its internal intent engine is unhealthy, a timeout is returned
        # instead. Both are reported honestly; neither is a success.
        assert datasources.ok is False
        assert datasources.error_code in {
            "AGNTID_INTERNAL_INVOCATION_ERROR",
            "AGNTID_RUNTIME_TIMEOUT",
            "POLICY_DENIED",
        }
        if datasources.error_code == "AGNTID_INTERNAL_INVOCATION_ERROR":
            assert datasources.stages == []
