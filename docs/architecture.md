# Architecture

## Vertical slice

`POST /api/v1/investigations` → `InvestigationService.create_record` (SQLAlchemy)
→ background `asyncio.Task` → `AgntIDClient.connect()` + `list_tools()` →
`build_investigation_graph()` → node `check_mcp_availability` invokes the
approved `grafana.search_dashboards` tool through AgntID → central evidence sink
→ `incident_analyst` correlates → `remediation_agent` proposes →
`validate_evidence` drops unsupported references → `generate_report` → DB +
SSE stream → Next.js detail page.

## Components

| Layer | Files | Responsibility |
| --- | --- | --- |
| Config | `backend/core/config.py`, `configs/*.yaml` | Env settings, tool and agent catalogues |
| Persistence | `backend/database/`, `migrations/` | ORM models, sessions, Alembic revision |
| API | `backend/api/`, `backend/main.py` | REST, SSE, auth, CORS, error envelope |
| Services | `backend/services/` | Investigation lifecycle, audit, events, LLM |
| Graph | `agents/graph.py`, `agents/state.py` | StateGraph, conditional fan-out, fan-in |
| Agents | `agents/*_agent.py`, `agents/orchestrator.py` | Seven specialists with prompts |
| Gateway | `integrations/agntid/` | Mandatory MCP client, health, registry |
| Adapters | `integrations/grafana/`, `github/`, `daytona/` | Capability wrappers |
| UI | `frontend/` | Next.js App Router dark dashboard |

## State and reducers

`InvestigationState` is a `TypedDict`. `evidence`, `errors` and
`execution_trace` use `operator.add` reducers so concurrent specialists can
write safely; `progress` uses a `max` reducer. The graph sets
`recursion_limit` from settings and each node is wrapped in `asyncio.wait_for`.

## Execution flow

```
START → parse_incident → plan_investigation → check_mcp_availability
      → [metrics_agent | logs_agent | tracing_agent | github_agent] (parallel)
      → correlate_evidence → analyze_root_cause → generate_remediation
      → validate_evidence → generate_report → END
```

Conditional edges route to the four specialists based on `tool_availability`.
A missing integration produces a degraded finding and a limitation, not an
aborted run.

## Persistence

Tables: `investigations`, `evidence_items`, `agent_findings`,
`execution_events`, `remediation_recommendations`, `tool_execution_audits`.
Schema is managed exclusively by `migrations/versions/0001_initial_schema.py`.

## Observability

Every tool invocation is logged with tool name, outcome, error code,
correlation id, duration and redacted arguments, and can be persisted into
`tool_execution_audits`. Progress events are written to `execution_events` and
fanned out over Server-Sent Events.
