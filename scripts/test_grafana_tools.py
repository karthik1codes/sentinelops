"""Test Grafana tool discovery and real invocation through AgntID.

Run on Windows CMD:
    python scripts\test_grafana_tools.py

This records the known ``grafana_list_datasources`` failure precisely instead
of hiding it. It does not contact Grafana directly.
"""

from __future__ import annotations

import asyncio
import json

from integrations.agntid import AgntIDClient, ToolRegistry
from integrations.agntid.health import check_runtime_health
from integrations.grafana.capabilities import GrafanaCapabilities


async def main() -> None:
    from backend.core.config import get_settings

    settings = get_settings()
    registry = ToolRegistry.from_yaml(approved_names=settings.approved_tool_names)
    health = await check_runtime_health()
    if not health.mcp_ready:
        print(f"AgntID runtime not ready: {health.error or health.state}")
        return

    client = AgntIDClient(registry=registry)
    try:
        await client.connect()
        tools = await client.list_tools()
        print("Grafana tools discovered:")
        for tool in tools:
            if tool.name.startswith("grafana_"):
                print(f"  {tool.name}: required={tool.input_schema.get('required', [])}")
        caps = GrafanaCapabilities(
            client, registry, prompt="Investigate elevated API errors in the checkout service."
        )
        print("\nSearch:", json.dumps(
            (await caps.search_dashboards("checkout")).__dict__,
            indent=2,
            default=str,
        )[:1500])
        print("\nDatasources:", json.dumps(
            (await caps.list_datasources()).__dict__,
            indent=2,
            default=str,
        )[:2000])
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
