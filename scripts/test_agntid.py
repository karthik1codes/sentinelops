"""Diagnose AgntID runtime health, discovery, schemas and invocation.

Run on Windows CMD:
    python scripts\test_agntid.py

Read-only. Secrets are redacted. A discovered tool is never reported as working
unless a real invocation succeeds.
"""

from __future__ import annotations

import asyncio
import json

from integrations.agntid import AgntIDClient, ToolRegistry
from integrations.agntid.health import check_runtime_health


async def main() -> None:
    registry = ToolRegistry.from_yaml()
    health = await check_runtime_health()
    print("=== RUNTIME HEALTH ===")
    print(json.dumps(health.__dict__, indent=2, default=str))
    if not health.mcp_ready:
        print("AgntID MCP is not ready — stopping (fail closed).")
        return

    client = AgntIDClient(registry=registry)
    try:
        await client.connect()
        tools = await client.list_tools()
        print(f"\n=== DISCOVERED TOOLS ({len(tools)}) ===")
        for tool in tools:
            canonical = registry.canonical_from_mcp(tool.name) or "(unregistered)"
            print(f"- {tool.name}  ->  {canonical}")
            print(f"    required: {tool.input_schema.get('required', [])}")
        print("\n=== DISCOVERY vs REGISTRATION ===")
        discovered = {tool.name for tool in tools}
        for spec in registry.specs():
            print(
                f"{spec.canonical:38} discovered={spec.mcp_name in discovered!s:5} "
                f"approved={registry.status(spec.canonical).approved!s:5}"
            )
        print("\n=== TEST INVOCATION ===")
        if registry.eligibility("grafana.search_dashboards").allowed:
            result = await client.invoke(
                "grafana.search_dashboards",
                {"query": "api", "limit": 2},
                prompt=(
                    "Search Grafana dashboards matching query 'api' using "
                    "grafana_search_dashboards to investigate elevated API errors."
                ),
            )
            print(json.dumps(
                {
                    "tool": result.tool_name,
                    "ok": result.ok,
                    "error_code": result.error_code,
                    "execution_status": result.execution_status,
                    "correlation_id": result.correlation_id,
                    "duration_ms": result.duration_ms,
                    "terminal_stages": [s.get("step") for s in result.stages if s.get("status") != "passed"],
                },
                indent=2,
            ))
        else:
            print("grafana.search_dashboards is not approved; invocation skipped (fail closed).")
    except Exception as exc:  # noqa: BLE001
        print(f"DIAGNOSTIC ERROR: {type(exc).__name__}: {str(exc)[:500]}")
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
