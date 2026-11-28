# Troubleshooting & known AgntID issue

## Investigation of the reported Grafana failure (live runtime)

Environment inspected on 2026-11-28:

- `agntid-runtime-achr-runtime-1` healthy on ports 8080 (UI) and 8082 (MCP).
- `grafana-mcp` container healthy, endpoint `http://host.docker.internal:8000/mcp`.
- `GET http://localhost:8080/ready` → `status: ready`,
  `mcp.tool_count: 10`, `mcp.mounted_servers: ["grafana"]`.

### 1. Tool discovery

`ClientSession.list_tools()` through `http://localhost:8082/mcp` returned 10
tools:

```
grafana_check_datasources_health   grafana_get_datasource
grafana_list_datasources           grafana_search_dashboards
grafana_search_folders             agntid_task_open
agntid_task_close                  agntid_delegation_open
agntid_delegation_close            agntid_action_update
```

The unrestricted configuration previously mounting 22 tools is not what this
runtime exposes now; with `--enabled-tools=search,datasource` five Grafana
actions are visible. The Prometheus/Loki/Tempo tool names in the product brief
are **not** exposed by this deployment.

### 2. Schema inspection

The five Grafana tools expose JSON-object input schemas. Protected tools also
carry injected AgntID fields: `agntid_task_id`, `agntid_delegation_id`,
`agntid_approval`. `agntid_task_open` requires `task_id`, `agent_id`, `user_id`
and `prompt`.

### 3. Discovered names vs registered names

`configs/tools.yaml` maps canonical names (`grafana.search_dashboards`) to MCP
names (`grafana_search_dashboards`). Discovery matches are recorded by
`ToolRegistry.register_discovered()`. Unregistered `agntid_*` tools are the
runtime's own task/delegation glue, not Grafana capabilities.

### 4. Exact failure — `grafana_list_datasources`

Calling the tool through AgntID returns:

```
Error executing tool grafana_list_datasources: 'NoneType' object is not callable
```

Key observations:

- The error text is **not** a JSON execution-flow envelope; there is no
  `correlation_id`, no `steps`, and no `final_outcome`.
- It occurs **before** `guardrail_validation`, `intent_parsing`,
  `policy_evaluation`, `credentials`, `transport` and `upstream` stages.
- It reproduces both with and without `agntid_task_id`.
- Argument validation is not the cause: `{"limit": 5}` matches the schema.

**Conclusion:** the failure is inside AgntID's own tool invocation/adapter
layer for this tool — most likely a registered handler that resolves to `None`
(the upstream callable was never bound or the discovered name and the
registered handler name diverged). It is **not** a SentinelOps argument or
policy problem, and the upstream Grafana MCP server never receives the call.
SentinelOps classifies it as `AGNTID_INTERNAL_INVOCATION_ERROR`, marks the tool
`degraded`, and records it in evidence limitations and the audit table.

### 5. `grafana_search_dashboards` is conditional, not simply "working"

- Without task context: `TASK_CONTEXT_MISSING` (denied at intent stage).
- With a vague task: `DECISION_CALL_LOW_CONFIDENCE` (confidence 0.31–0.4),
  fail-closed; policy evaluation is skipped.
- With a precise task that names the tool and the resource, a real invocation
  **succeeded** (`isError: false`, stages passed, `__agntid_result.answer`
  populated). The response format is a text JSON envelope with
  `__agntid_execution_flow` and `__agntid_result.approved_facts`.
- During later testing the runtime's internal intent engine intermittently
  returned `Failed to communicate with runtime ... Read timed out`. SentinelOps
  classifies this as `AGNTID_RUNTIME_TIMEOUT`, retries once, and reports that
  no upstream operation was confirmed. **A timeout is never success.**

### 6. Likely location of the defect

Outside this repository: the customer-hosted AgntID runtime's adapter that
maps `grafana.list_datasources` to its upstream handler, and separately its
intent-engine HTTP call to the internal runtime socket. SentinelOps cannot fix
either without bypassing policy, which is prohibited.

### 7. Diagnostic scripts

```cmd
set PYTHONPATH=.
python scripts\test_agntid.py
python scripts\test_grafana_tools.py
python scripts\check_connections.py
```

For a live regression test:

```cmd
set SENTINELOPS_LIVE_TESTS=1
python -m pytest tests\integration -m integration -s
```

## Other common problems

| Symptom | Cause | Action |
| --- | --- | --- |
| `401 AUTH_REQUIRED` | No `X-API-Key` | Add the key in UI Settings or set env keys |
| `503`/disconnected integrations | `AGNTID_MCP_URL` unreachable | Start runtime; check `/ready` |
| All Grafana tools unapproved | `AGNTID_APPROVED_TOOLS` empty | Approve in AgntID UI and mirror names in `.env` |
| Investigation stuck `queued` | Background task awaiting slow AgntID intent engine | Check backend log; task is bounded and will finish degraded |
| PostgreSQL connection refused | Container not started | `docker compose up -d postgres` then `alembic upgrade head` |
| `502 Bad Gateway` while pulling `postgres:16-alpine` | Docker Desktop engine/registry proxy failure (observed in this environment: `request returned 502 Bad Gateway for API route ... /images/create?fromImage=docker.io/library/postgres&tag=16-alpine`) | Restart Docker Desktop, retry `docker compose pull postgres`, or use a locally available image tag. PostgreSQL DDL was verified offline with `alembic upgrade head --sql`; live runtime checks used a temporary SQLite URL. |
| Frontend shows no data | Backend down or missing API key | Start backend; set key in Settings |
| `No module named integrations` | Running a script from the wrong directory | `cd E:\sentinelops` then `set PYTHONPATH=.` |

## Fail-closed behaviour summary

- AgntID disconnected → every agent reports missing data, confidence
  `Insufficient evidence`.
- Discovery succeeds but invocation fails → integration `degraded`, no evidence.
- Tool denied by policy → no invocation attempted (`TOOL_NOT_APPROVED`).
- Invalid arguments → `AgntIDInvalidArguments` before any network call.
- Timeout → bounded retry, then explicit error; never reported as success.
