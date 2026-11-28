"""Investigation lifecycle service: graph execution, persistence and streaming."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.graph import GraphRuntime, build_investigation_graph
from agents.state import initial_state
from backend.core.config import Settings, get_settings
from backend.core.logging import get_logger, log_event
from backend.core.security import redact_secrets
from backend.database.base import (
    AgentFindingRecord,
    EvidenceRecord,
    ExecutionEventRecord,
    InvestigationRecord,
    RemediationRecord,
)
from backend.database.session import get_session_factory
from backend.schemas.evidence import RemediationRecommendation
from backend.schemas.report import IncidentReport
from backend.schemas.investigation import InvestigationRequest
from backend.services.audit_service import AuditService
from backend.services.event_bus import InvestigationEventBus, event_bus
from backend.services.llm import LLMService
from integrations.agntid.client import AgntIDClient
from integrations.agntid.exceptions import AgntIDError
from integrations.agntid.health import check_runtime_health
from integrations.agntid.tool_registry import ToolRegistry
from integrations.github.client import GitHubClient
from integrations.grafana.capabilities import GrafanaCapabilities

logger = get_logger("sentinelops.investigations")
AGENTS_CONFIG = "configs/agents.yaml"


class InvestigationService:
    """Create, run, persist and query investigations."""

    def __init__(
        self,
        settings: Settings | None = None,
        bus: InvestigationEventBus | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.bus = bus or event_bus
        self.audit = AuditService(get_session_factory())
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancelled: set[str] = set()
        self._sequence: dict[str, int] = {}

    # -- registry / runtime ------------------------------------------------
    def registry(self) -> ToolRegistry:
        return ToolRegistry.from_yaml(approved_names=self.settings.approved_tool_names)

    @staticmethod
    def availability(registry: ToolRegistry) -> dict[str, bool]:
        return {
            "metrics": registry.eligibility("grafana.query_prometheus").allowed,
            "logs": registry.eligibility("grafana.query_loki_logs").allowed,
            "dashboards": registry.eligibility("grafana.search_dashboards").allowed,
            "github": any(
                registry.status(s.canonical).discovered and registry.status(s.canonical).approved
                for s in registry.specs("github")
            ),
            "tracing": any(
                registry.status(s.canonical).discovered
                and registry.status(s.canonical).approved
                for s in registry.specs()
                if "tempo" in s.mcp_name.lower()
            ),
            "daytona": self_daytona_configured(),
        }

    # -- CRUD --------------------------------------------------------------
    def create_record(self, request: InvestigationRequest, session: Session) -> InvestigationRecord:
        record = InvestigationRecord(
            id=str(uuid.uuid4()),
            title=f"Investigation: {request.affected_service}",
            incident_description=request.incident_description,
            affected_service=request.affected_service,
            severity=request.severity,
            status="pending",
            execution_status="queued",
            confidence="Insufficient evidence",
            current_agent=None,
            progress=0.0,
            time_range={
                "start_time": request.start_time.isoformat() if request.start_time else None,
                "end_time": request.end_time.isoformat() if request.end_time else None,
            },
            investigation_plan={},
            tool_availability={},
            findings={},
            errors=[],
            report=None,
        )
        session.add(record)
        session.commit()
        return record

    def start(self, investigation_id: str, request: InvestigationRequest, principal: str) -> None:
        """Launch the investigation as a background task."""
        if investigation_id in self._tasks:
            return
        task = asyncio.create_task(
            self._execute(investigation_id, request, principal),
            name=f"investigation-{investigation_id}",
        )
        self._tasks[investigation_id] = task
        task.add_done_callback(lambda _t: self._tasks.pop(investigation_id, None))

    def cancel(self, investigation_id: str) -> bool:
        self._cancelled.add(investigation_id)
        task = self._tasks.get(investigation_id)
        if task is not None:
            task.cancel()
        with self.session_factory() as session:
            record = session.get(InvestigationRecord, investigation_id)
            if record is None:
                return False
            record.status = "cancelled"
            record.execution_status = "cancelled"
            session.commit()
        return True

    @property
    def session_factory(self) -> Any:
        return get_session_factory()

    def get(self, investigation_id: str, session: Session) -> InvestigationRecord | None:
        return session.get(InvestigationRecord, investigation_id)

    def list(self, session: Session, *, limit: int = 50) -> list[InvestigationRecord]:
        return list(
            session.scalars(
                select(InvestigationRecord)
                .order_by(InvestigationRecord.created_at.desc())
                .limit(limit)
            )
        )

    def timeline(self, investigation_id: str, session: Session) -> list[dict[str, Any]]:
        report = self.get(investigation_id, session)
        if report and report.report:
            return list(report.report.get("timeline") or [])
        events = session.scalars(
            select(ExecutionEventRecord)
            .where(ExecutionEventRecord.investigation_id == investigation_id)
            .order_by(ExecutionEventRecord.sequence)
        )
        return [
            {
                "timestamp": e.timestamp.isoformat() if e.timestamp else None,
                "title": e.message,
                "description": e.message,
                "source": e.agent or "orchestrator",
                "severity": "info",
            }
            for e in events
        ]

    def evidence(self, investigation_id: str, session: Session) -> list[EvidenceRecord]:
        return list(
            session.scalars(
                select(EvidenceRecord)
                .where(EvidenceRecord.investigation_id == investigation_id)
                .order_by(EvidenceRecord.timestamp)
            )
        )

    def agent_findings(self, investigation_id: str, session: Session) -> list[AgentFindingRecord]:
        return list(
            session.scalars(
                select(AgentFindingRecord)
                .where(AgentFindingRecord.investigation_id == investigation_id)
                .order_by(AgentFindingRecord.created_at)
            )
        )

    # -- execution ---------------------------------------------------------
    async def _execute(
        self, investigation_id: str, request: InvestigationRequest, principal: str
    ) -> None:
        """Run the graph with live AgntID when available, else degraded mode."""
        registry = self.registry()
        runtime_health = await check_runtime_health(self.settings)
        client: AgntIDClient | None = None
        grafana: GrafanaCapabilities | None = None
        github: GitHubClient | None = None
        prompt = request.incident_description
        try:
            if runtime_health.mcp_ready:
                client = AgntIDClient(
                    self.settings,
                    registry=registry,
                    audit_sink=self.audit.record_tool_execution,
                )
                await client.connect()
                await client.list_tools()
                grafana = GrafanaCapabilities(
                    client,
                    registry,
                    prompt=prompt,
                    service=request.affected_service,
                    investigation_id=investigation_id,
                )
                github = GitHubClient(
                    client,
                    registry,
                    prompt=prompt,
                    investigation_id=investigation_id,
                )
            else:
                log_event(
                    logger,
                    "agntid.unavailable",
                    reason=runtime_health.error or runtime_health.state,
                )
        except AgntIDError as exc:
            log_event(logger, "agntid.connect_failed", error=redact_secrets(str(exc)))
            if client is not None:
                await client.close()
            client = None
            grafana = None
            github = None

        self._mark_running(investigation_id)
        evidence_sink: list[dict[str, Any]] = []

        async def event_sink(event: dict[str, Any]) -> None:
            sequence = self._sequence.get(investigation_id, 0) + 1
            self._sequence[investigation_id] = sequence
            event["sequence"] = sequence
            if event.get("event_type") == "agent_started" and event.get("agent"):
                self._mark_current_agent(investigation_id, str(event["agent"]))
            await self.bus.publish(investigation_id, event)
            self._persist_event(investigation_id, event)

        runtime = GraphRuntime(
            registry=registry,
            settings=self.settings,
            grafana=grafana,
            github=github,
            llm=LLMService(self.settings),
            evidence_sink=evidence_sink,
            event_sink=event_sink,
            is_cancelled=lambda: self._is_cancelled(investigation_id),
            default_repository=self.settings.github_default_repository,
        )
        graph = build_investigation_graph(runtime)
        availability = self.availability(registry)
        availability["_runtime"] = {
            "state": runtime_health.state_label,
            "mounted_servers": runtime_health.mounted_servers,
            "error": runtime_health.error,
            "discovered_tools": len(await client.list_tools()) if client else 0,
        }
        state = initial_state(
            investigation_id=investigation_id,
            incident_description=request.incident_description,
            affected_service=request.affected_service,
            severity=request.severity,
            prompt=prompt,
            time_range={
                "start_time": request.start_time.isoformat() if request.start_time else None,
                "end_time": request.end_time.isoformat() if request.end_time else None,
            },
            affected_services=[request.affected_service],
            tool_availability=availability,
        )
        try:
            result = await graph.ainvoke(
                state, config={"recursion_limit": self.settings.graph_recursion_limit}
            )
        except asyncio.CancelledError:
            await event_sink(
                {
                    "event_type": "cancelled",
                    "agent": None,
                    "message": "Investigation was cancelled.",
                    "payload": {},
                }
            )
            return
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "graph.failed", error=redact_secrets(str(exc)))
            await event_sink(
                {
                    "event_type": "error",
                    "agent": None,
                    "message": f"Investigation failed: {redact_secrets(str(exc))}",
                    "payload": {},
                }
            )
            self._mark_failed(investigation_id, str(exc))
            return
        finally:
            if client is not None:
                await client.close()

        if self._is_cancelled(investigation_id):
            result["execution_status"] = "cancelled"
        self._persist_result(investigation_id, result, availability, registry)

    def _mark_running(self, investigation_id: str) -> None:
        try:
            with self.session_factory() as session:
                record = session.get(InvestigationRecord, investigation_id)
                if record and record.status not in {"cancelled", "failed"}:
                    record.status = "running"
                    record.execution_status = "running"
                    session.commit()
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "status.update_failed", error=redact_secrets(str(exc)))

    def _mark_current_agent(self, investigation_id: str, agent: str) -> None:
        try:
            with self.session_factory() as session:
                record = session.get(InvestigationRecord, investigation_id)
                if record and record.status not in {"cancelled", "failed"}:
                    record.current_agent = agent
                    session.commit()
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "agent.update_failed", error=redact_secrets(str(exc)))

    def _is_cancelled(self, investigation_id: str) -> bool:
        return investigation_id in self._cancelled

    def _persist_event(self, investigation_id: str, event: dict[str, Any]) -> None:
        try:
            with self.session_factory() as session:
                session.add(
                    ExecutionEventRecord(
                        investigation_id=investigation_id,
                        sequence=int(event.get("sequence") or 0),
                        event_type=str(event.get("event_type", "progress")),
                        agent=event.get("agent"),
                        message=str(event.get("message", ""))[:2000],
                        payload=event.get("payload") or {},
                        timestamp=datetime.now(timezone.utc),
                    )
                )
                session.commit()
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "event.persistence_failed", error=redact_secrets(str(exc)))

    def _mark_failed(self, investigation_id: str, error: str) -> None:
        try:
            with self.session_factory() as session:
                record = session.get(InvestigationRecord, investigation_id)
                if record:
                    record.status = "failed"
                    record.execution_status = "failed"
                    record.errors = [redact_secrets(error)]
                    session.commit()
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "status.persistence_failed", error=redact_secrets(str(exc)))

    def _persist_result(
        self,
        investigation_id: str,
        result: dict[str, Any],
        availability: dict[str, Any],
        registry: ToolRegistry,
    ) -> None:
        """Persist every artifact produced by the graph."""
        try:
            with self.session_factory() as session:
                record = session.get(InvestigationRecord, investigation_id)
                if record is None:
                    return
                record.status = "completed" if result.get("execution_status") == "completed" else "failed"
                if self._is_cancelled(investigation_id):
                    record.status = "cancelled"
                record.execution_status = str(result.get("execution_status", "failed"))
                record.confidence = str(result.get("confidence", "Insufficient evidence"))
                record.current_agent = None
                record.progress = float(result.get("progress") or 0.0)
                record.tool_availability = availability
                record.investigation_plan = result.get("investigation_plan") or {}
                record.errors = [str(e) for e in (result.get("errors") or [])]

                for item in result.get("evidence") or []:
                    if not isinstance(item, dict):
                        continue
                    session.add(
                        EvidenceRecord(
                            id=str(item.get("evidence_id") or uuid.uuid4()),
                            investigation_id=investigation_id,
                            source=str(item.get("source", "")),
                            tool_name=str(item.get("tool_name", "")),
                            timestamp=item.get("timestamp") or datetime.now(timezone.utc),
                            service=str(item.get("service", "")),
                            description=str(item.get("description", "")),
                            raw_reference=str(item.get("raw_reference", "")),
                            confidence=str(item.get("confidence", "Medium")),
                            metadata_json=item.get("metadata") or {},
                        )
                    )
                finding_keys = {
                    "metrics_findings": "metrics_agent",
                    "logs_findings": "logs_agent",
                    "tracing_findings": "tracing_agent",
                    "github_findings": "github_agent",
                }
                findings_out: dict[str, Any] = {}
                for key, agent_name in finding_keys.items():
                    value = result.get(key)
                    if isinstance(value, dict):
                        findings_out[agent_name] = value
                        session.add(
                            AgentFindingRecord(
                                investigation_id=investigation_id,
                                agent_name=agent_name,
                                status=str(value.get("status", "completed")),
                                summary=str(value.get("summary", "")),
                                payload=value,
                            )
                        )
                record.findings = findings_out

                recommendations = result.get("remediation_recommendations") or []
                for item in recommendations:
                    if not isinstance(item, dict):
                        continue
                    model = RemediationRecommendation.model_validate(item)
                    session.add(
                        RemediationRecord(
                            id=model.id or str(uuid.uuid4()),
                            investigation_id=investigation_id,
                            title=model.title,
                            payload=model.model_dump(mode="json"),
                            status="proposed",
                            auto_execute_allowed=False,
                        )
                    )

                report_data = result.get("report")
                if isinstance(report_data, dict):
                    try:
                        report = IncidentReport.model_validate(report_data)
                        record.report = report.model_dump(mode="json")
                    except Exception as exc:  # noqa: BLE001
                        log_event(logger, "report.validation_failed", error=redact_secrets(str(exc)))
                        record.report = report_data
                session.commit()
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "result.persistence_failed", error=redact_secrets(str(exc)))


def self_daytona_configured() -> bool:
    """Daytona capability flag (credentials only; no connection is attempted)."""
    settings = get_settings()
    return bool(settings.daytona_api_key and settings.daytona_api_url)
