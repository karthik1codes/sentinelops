"""LangGraph StateGraph orchestration for investigations.

Workflow:
  START -> parse -> plan -> check MCP availability
        -> (metrics | logs | tracing | github)  [conditional, concurrent]
        -> correlate -> analyze -> remediate -> validate -> report -> END

Every node is bounded by a timeout, checks cancellation, and emits a trace
event. Specialist failures are captured as degraded findings; they never abort
unrelated investigations.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from langgraph.graph import END, START, StateGraph

from agents._base import make_finding
from agents.github_agent import GitHubInvestigationAgent
from agents.incident_analyst import IncidentAnalysisAgent
from agents.logs_agent import LogsInvestigationAgent
from agents.metrics_agent import MetricsInvestigationAgent
from agents.orchestrator import SREOrchestrator
from agents.remediation_agent import RemediationPlanningAgent
from agents.state import InvestigationState
from agents.tracing_agent import TracingInvestigationAgent
from backend.core.config import Settings, get_settings
from backend.core.logging import get_logger, log_event
from backend.core.security import redact_secrets
from backend.schemas.evidence import AgentFinding
from backend.services.llm import LLMService
from integrations.agntid.tool_registry import ToolRegistry
from integrations.common.models import CapabilityResult
from integrations.github.client import GitHubClient
from integrations.grafana.capabilities import GrafanaCapabilities

logger = get_logger("sentinelops.graph")

EventSink = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass
class GraphRuntime:
    """Dependencies injected into graph nodes (never into agent prompts as tools)."""

    registry: ToolRegistry
    settings: Settings = field(default_factory=get_settings)
    grafana: GrafanaCapabilities | None = None
    github: GitHubClient | None = None
    llm: LLMService | None = None
    evidence_sink: list[dict[str, Any]] = field(default_factory=list)
    event_sink: EventSink | None = None
    is_cancelled: Callable[[], bool] = lambda: False
    default_repository: str = ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _emit(runtime: GraphRuntime, state: dict[str, Any], event_type: str, message: str, **payload: Any) -> dict[str, Any]:
    event = {
        "investigation_id": state.get("investigation_id", ""),
        "event_type": event_type,
        "agent": payload.pop("agent", None),
        "message": redact_secrets(message, max_length=1000),
        "timestamp": _now(),
        "payload": {k: redact_secrets(v, max_length=1000) for k, v in payload.items()},
    }
    if runtime.event_sink is not None:
        try:
            await runtime.event_sink(event)
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "event_publish_failed", error=redact_secrets(str(exc)))
    return event


def _availability(runtime: GraphRuntime) -> dict[str, bool]:
    reg = runtime.registry
    return {
        "metrics": reg.eligibility("grafana.query_prometheus").allowed,
        "logs": reg.eligibility("grafana.query_loki_logs").allowed,
        "dashboards": reg.eligibility("grafana.search_dashboards").allowed,
        "github": any(s.discovered and s.approved for s in (reg.status(x.canonical) for x in reg.specs("github"))),
        "tracing": any(
            s.discovered and s.approved
            for s in (reg.status(x.canonical) for x in reg.specs() if "tempo" in x.mcp_name.lower())
        ),
        "agntid": True,
    }


def build_investigation_graph(runtime: GraphRuntime) -> Any:
    """Compile and return the investigation StateGraph."""
    orchestrator = SREOrchestrator()
    builder = StateGraph(InvestigationState)

    # -- nodes -------------------------------------------------------------
    async def parse_incident(state: InvestigationState) -> dict[str, Any]:
        event = await _emit(runtime, state, "started", "Incident received; parsing affected services.")
        return {
            "execution_status": "running",
            "execution_trace": [event],
            "progress": 0.05,
        }

    async def plan_investigation(state: InvestigationState) -> dict[str, Any]:
        availability = dict(state.get("tool_availability") or _availability(runtime))
        plan = orchestrator.create_plan(availability, state.get("affected_services") or [])
        event = await _emit(
            runtime, state, "progress", "Investigation plan created.",
            steps=len(plan["steps"]),
        )
        return {"investigation_plan": plan, "execution_trace": [event], "progress": 0.1}

    async def check_mcp_availability(state: InvestigationState) -> dict[str, Any]:
        availability = _availability(runtime)
        missing = [name for name, ok in availability.items() if not ok]
        trace: list[dict[str, Any]] = []
        evidence: list[dict[str, Any]] = []
        if availability["dashboards"] and runtime.grafana is not None and not runtime.is_cancelled():
            # A real invocation is the only way to confirm a discovered/approved
            # tool works. Dashboard search is the only Grafana capability
            # currently confirmed invocable through this AgntID deployment.
            try:
                before = len(runtime.evidence_sink)
                search = await asyncio.wait_for(
                    runtime.grafana.search_dashboards(
                        str(state.get("affected_service", "")), limit=5
                    ),
                    timeout=runtime.settings.agent_timeout_seconds,
                )
                evidence = runtime.evidence_sink[before:]
                call_event = await _emit(
                    runtime, state, "tool_call" if search.status == "available" else "warning",
                    f"grafana.search_dashboards: {search.status}",
                    tool="grafana.search_dashboards",
                    status=search.status,
                    error=search.error,
                )
                trace.append(call_event)
            except asyncio.TimeoutError:
                trace.append(
                    await _emit(runtime, state, "error", "Grafana dashboard search timed out.")
                )
        event = await _emit(
            runtime, state, "warning" if missing else "progress",
            "Checked AgntID tool availability: "
            + (", ".join(missing) + " unavailable" if missing else "all required tools available"),
            availability=availability,
        )
        trace.append(event)
        return {
            "tool_availability": availability,
            "execution_trace": trace,
            "evidence": evidence,
            "progress": 0.15,
        }

    async def run_specialist(
        state: InvestigationState,
        *,
        agent_name: str,
        state_key: str,
        factory: Callable[[], Any],
        progress: float,
    ) -> dict[str, Any]:
        """Bounded, cancellable specialist execution with evidence capture."""
        if runtime.is_cancelled():
            return {
                state_key: make_finding(
                    agent_name=agent_name, summary="Investigation cancelled before this agent ran.",
                    status="skipped",
                ),
                "progress": progress,
            }
        started_event = await _emit(
            runtime, state, "agent_started", f"{agent_name} started.", agent=agent_name
        )
        before = len(runtime.evidence_sink)
        try:
            agent = factory()
            result = await asyncio.wait_for(
                agent.run(dict(state)), timeout=runtime.settings.agent_timeout_seconds
            )
        except asyncio.TimeoutError:
            result = make_finding(
                agent_name=agent_name,
                summary="Agent timed out; no evidence was produced.",
                errors=[f"Agent exceeded {runtime.settings.agent_timeout_seconds}s timeout."],
                status="failed",
            )
        except Exception as exc:  # noqa: BLE001
            result = make_finding(
                agent_name=agent_name,
                summary="Agent failed; no evidence was produced.",
                errors=[redact_secrets(f"{type(exc).__name__}: {exc}")],
                status="failed",
            )
        new_evidence = runtime.evidence_sink[before:]
        finished_event = await _emit(
            runtime, state, "agent_finished",
            f"{agent_name} finished with status {result.get('status')}.",
            agent=agent_name,
            status=result.get("status"),
            evidence=len(new_evidence),
        )
        finding = AgentFinding.model_validate(result)
        if finding.status == "failed":
            error_event = await _emit(
                runtime, state, "error", f"{agent_name}: {finding.summary}", agent=agent_name
            )
            return {
                state_key: result,
                "evidence": new_evidence,
                "errors": [finding.summary],
                "execution_trace": [started_event, finished_event, error_event],
                "progress": progress,
            }
        return {
            state_key: result,
            "evidence": new_evidence,
            "execution_trace": [started_event, finished_event],
            "progress": progress,
        }

    async def metrics_agent(state: InvestigationState) -> dict[str, Any]:
        if runtime.grafana is None:
            return await run_specialist(
                state, agent_name="metrics_agent", state_key="metrics_findings",
                factory=lambda: _UnavailableAgent("metrics_agent", "AgntID is unreachable; no Grafana tool could be called."),
                progress=0.3,
            )
        factory = lambda: MetricsInvestigationAgent(runtime.grafana)  # noqa: E731
        return await run_specialist(
            state, agent_name="metrics_agent", state_key="metrics_findings",
            factory=factory, progress=0.3,
        )

    async def logs_agent(state: InvestigationState) -> dict[str, Any]:
        if runtime.grafana is None:
            return await run_specialist(
                state, agent_name="logs_agent", state_key="logs_findings",
                factory=lambda: _UnavailableAgent("logs_agent", "AgntID is unreachable; no Loki tool could be called."),
                progress=0.4,
            )
        return await run_specialist(
            state, agent_name="logs_agent", state_key="logs_findings",
            factory=lambda: LogsInvestigationAgent(runtime.grafana),  # noqa: E731
            progress=0.4,
        )

    async def tracing_agent(state: InvestigationState) -> dict[str, Any]:
        return await run_specialist(
            state, agent_name="tracing_agent", state_key="tracing_findings",
            factory=lambda: TracingInvestigationAgent(runtime.registry), progress=0.5,
        )

    async def github_agent(state: InvestigationState) -> dict[str, Any]:
        if runtime.github is None:
            return await run_specialist(
                state, agent_name="github_agent", state_key="github_findings",
                factory=lambda: _UnavailableAgent("github_agent", "AgntID is unreachable; no GitHub tool could be called."),
                progress=0.6,
            )
        return await run_specialist(
            state, agent_name="github_agent", state_key="github_findings",
            factory=lambda: GitHubInvestigationAgent(runtime.github, runtime.default_repository),  # noqa: E731
            progress=0.6,
        )

    async def correlate_evidence(state: InvestigationState) -> dict[str, Any]:
        event = await _emit(
            runtime, state, "progress", "Correlating evidence from specialist agents.",
            evidence=len(state.get("evidence") or []),
        )
        return {"execution_trace": [event], "progress": 0.7}

    async def run_analysis_step(
        state: InvestigationState,
        *,
        agent_name: str,
        factory: Callable[[], Any],
        fallback: dict[str, Any],
        progress: float,
    ) -> dict[str, Any]:
        """Run a non-finding step (analyst/planner) with the same safety bounds."""
        if runtime.is_cancelled():
            return {**fallback, "progress": progress}
        started = await _emit(
            runtime, state, "agent_started", f"{agent_name} started.", agent=agent_name
        )
        try:
            result = await asyncio.wait_for(
                factory().run(dict(state)), timeout=runtime.settings.agent_timeout_seconds
            )
        except asyncio.TimeoutError:
            result = {**fallback, "errors": [f"{agent_name} timed out."]}
        except Exception as exc:  # noqa: BLE001
            result = {
                **fallback,
                "errors": [redact_secrets(f"{type(exc).__name__}: {exc}")],
            }
        finished = await _emit(
            runtime, state, "agent_finished", f"{agent_name} finished.", agent=agent_name
        )
        return {
            **result,
            "execution_trace": [started, finished],
            "progress": progress,
        }

    async def analyze_root_cause(state: InvestigationState) -> dict[str, Any]:
        return await run_analysis_step(
            state,
            agent_name="incident_analyst",
            factory=lambda: IncidentAnalysisAgent(runtime.llm),
            fallback={
                "root_cause_hypotheses": [],
                "confidence": "Insufficient evidence",
                "analysis_summary": "Incident analysis could not be completed.",
                "analysis_notes": {"facts": [], "assumptions": []},
            },
            progress=0.8,
        )

    async def generate_remediation(state: InvestigationState) -> dict[str, Any]:
        return await run_analysis_step(
            state,
            agent_name="remediation_agent",
            factory=lambda: RemediationPlanningAgent(),
            fallback={"remediation_recommendations": [], "remediation_policy": RemediationPlanningAgent.SAFETY_POLICY},
            progress=0.88,
        )

    async def validate_evidence(state: InvestigationState) -> dict[str, Any]:
        """Drop unsupported references; never invent missing evidence."""
        known = {str(item.get("evidence_id")) for item in (state.get("evidence") or []) if isinstance(item, dict)}
        hypotheses: list[dict[str, Any]] = []
        for hypothesis in state.get("root_cause_hypotheses") or []:
            cleaned = dict(hypothesis)
            cleaned["supporting_evidence"] = [
                ref for ref in cleaned.get("supporting_evidence", []) if str(ref) in known
            ]
            hypotheses.append(cleaned)
        for key in ("metrics_findings", "logs_findings", "tracing_findings", "github_findings"):
            finding = state.get(key)
            if isinstance(finding, dict) and finding.get("supporting_evidence"):
                finding["supporting_evidence"] = [
                    ref for ref in finding["supporting_evidence"] if str(ref) in known
                ]
        event = await _emit(
            runtime, state, "progress", "Evidence validation complete.",
            evidence=len(known),
        )
        return {
            "root_cause_hypotheses": hypotheses,
            "execution_status": "validated",
            "execution_trace": [event],
            "progress": 0.94,
        }

    async def generate_report(state: InvestigationState) -> dict[str, Any]:
        report = {
            "incident_id": state.get("investigation_id", ""),
            "title": f"Investigation: {state.get('affected_service', 'unknown service')}",
            "severity": state.get("severity", "medium"),
            "summary": state.get("analysis_summary") or "No correlated evidence was available.",
            "affected_services": state.get("affected_services") or [],
            "timeline": _as_list(state.get("incident_timeline")),
            "metrics": state.get("metrics_findings"),
            "logs": state.get("logs_findings"),
            "traces": state.get("tracing_findings"),
            "github_changes": state.get("github_findings"),
            "root_cause_hypotheses": state.get("root_cause_hypotheses") or [],
            "confidence": state.get("confidence", "Insufficient evidence"),
            "remediation_plan": _as_list(state.get("remediation_recommendations")),
            "evidence": _as_list(state.get("evidence")),
            "limitations": _limitations(state),
            "created_at": _now(),
        }
        event = await _emit(runtime, state, "completed", "Investigation report generated.")
        return {
            "report": report,
            "execution_status": "completed",
            "execution_trace": [event],
            "progress": 1.0,
        }

    # -- graph wiring ------------------------------------------------------
    builder.add_node("parse_incident", parse_incident)
    builder.add_node("plan_investigation", plan_investigation)
    builder.add_node("check_mcp_availability", check_mcp_availability)
    builder.add_node("metrics_agent", metrics_agent)
    builder.add_node("logs_agent", logs_agent)
    builder.add_node("tracing_agent", tracing_agent)
    builder.add_node("github_agent", github_agent)
    builder.add_node("correlate_evidence", correlate_evidence)
    builder.add_node("analyze_root_cause", analyze_root_cause)
    builder.add_node("generate_remediation", generate_remediation)
    builder.add_node("validate_evidence", validate_evidence)
    builder.add_node("generate_report", generate_report)

    builder.add_edge(START, "parse_incident")
    builder.add_edge("parse_incident", "plan_investigation")
    builder.add_edge("plan_investigation", "check_mcp_availability")
    builder.add_conditional_edges(
        "check_mcp_availability",
        lambda state: ["metrics_agent", "logs_agent", "tracing_agent", "github_agent"],
    )
    builder.add_edge(
        ["metrics_agent", "logs_agent", "tracing_agent", "github_agent"], "correlate_evidence"
    )
    builder.add_edge("correlate_evidence", "analyze_root_cause")
    builder.add_edge("analyze_root_cause", "generate_remediation")
    builder.add_edge("generate_remediation", "validate_evidence")
    builder.add_edge("validate_evidence", "generate_report")
    builder.add_edge("generate_report", END)
    return builder.compile()


def _as_list(value: Any) -> list[Any]:
    """Extract analysis/remediation results from specialist wrapper findings."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("incident_timeline", "root_cause_hypotheses", "remediation_recommendations", "analysis_notes"):
            if key in value:
                return _as_list(value[key])
        if "observations" in value:
            return []
    return []


def _limitations(state: dict[str, Any]) -> list[str]:
    """Honest limitations derived from real agent results."""
    limitations: list[str] = []
    for key in ("metrics_findings", "logs_findings", "tracing_findings", "github_findings"):
        finding = state.get(key) or {}
        if not isinstance(finding, dict):
            continue
        for item in finding.get("missing_data") or []:
            limitations.append(f"{key}: {item}")
        for item in finding.get("errors") or []:
            limitations.append(f"{key}: {item}")
    if not state.get("evidence"):
        limitations.append("No confirmed evidence was collected; no conclusion can be drawn.")
    return limitations[:40]


class _UnavailableAgent:
    """Stand-in used when the AgntID client itself cannot be created."""

    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self.reason = reason

    async def run(self, _state: dict[str, Any]) -> dict[str, Any]:
        return make_finding(
            agent_name=self.name,
            summary=f"{self.name} unavailable: {self.reason}",
            missing=[self.reason],
            errors=[self.reason],
            status="degraded",
        )
