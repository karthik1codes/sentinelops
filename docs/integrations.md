# Integrations

## AgntID (mandatory)

`integrations/agntid/client.py` uses the installed `mcp` client library
(1.26.x) `streamable_http_client` with an `httpx.AsyncClient`, then
`ClientSession.initialize()`. The endpoint is `AGNTID_MCP_URL`
(default `http://localhost:8082/mcp`).

Protected tools require a task: the client opens a task with
`agntid_task_open` using a precise, user-derived intent, passes
`agntid_task_id` on the call, and closes the task in `finally`. A vague task is
denied by AgntID's intent engine (`DECISION_CALL_LOW_CONFIDENCE`), so prompts
explicitly name the tool and the resource.

Status dimensions are separate: discovery (`list_tools`), operator approval
(`AGNTID_APPROVED_TOOLS`, mirroring the AgntID policy UI), and invocation
(`ToolInvocationResult.ok`). Timeouts, denials, unavailable tools and runtime
errors are classified into stable error codes.

## Grafana (through AgntID only)

`integrations/grafana/capabilities.py` verifies each tool against
`configs/tools.yaml` before calling it. There is no direct HTTP client.

Live discovery in this deployment returned five tools:

- `grafana_search_dashboards` — **confirmed executable** through AgntID when a
  correctly prepared task is supplied.
- `grafana_search_folders`, `grafana_get_datasource`,
  `grafana_check_datasources_health` — discovered; approval and invocation
  depend on operator configuration.
- `grafana_list_datasources` — discovered and approved but **broken inside
  AgntID**; see troubleshooting.
- `grafana_query_prometheus`, `grafana_query_loki_logs` — not exposed by the
  mounted Grafana MCP server, so metrics and log querying are incomplete.

## GitHub (through AgntID only)

`integrations/github/client.py` inspects repositories, commits, PRs, issues,
workflow runs and code with read-only tools. No GitHub MCP server is mounted in
the current deployment, so the integration reports `disconnected`. Write verbs
(`create`, `update`, `delete`, `merge`, `push`, `write`, `approve`) are denied
by `configs/tools.yaml` patterns.

## Daytona (optional)

`integrations/daytona/client.py` dynamically detects whatever Daytona SDK is
installed; it does not guess method names. With no SDK and no credentials it
reports `unavailable`. `executor.py` permits only fixed allowlisted commands
(`python --version`, `uname -a`, `df -h`, `uptime`, `free -m`), with timeouts,
sandbox cleanup and audit records. No secrets are written into scripts.

## Prometheus / Loki / Tempo

They are backends of the upstream MCP servers, not direct SentinelOps
connections. Capability status is derived from actually discovered and
invocable tools, never from documentation.
