"""Incident Analysis Agent — correlate evidence, timeline and hypotheses."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.core.logging import get_logger, log_event
from backend.core.security import redact_secrets
from backend.schemas.evidence import RootCauseHypothesis
from backend.services.llm import LLMService
from agents._base import load_prompt

logger = get_logger("sentinelops.incident_analyst")


def _as_timestamp(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value or datetime.now(timezone.utc).isoformat())


def _finding(state: dict[str, Any], key: str) -> dict[str, Any]:
    value = state.get(key) or {}
    return value if isinstance(value, dict) else {}


class IncidentAnalysisAgent:
    name = "incident_analyst"
    role = "Correlate evidence, build a timeline and rank root-cause hypotheses."
    system_prompt = load_prompt("incident_analyst")
    tool_allowlist: list[str] = []
    stopping_condition = "Every hypothesis has supporting and counter evidence, or evidence is explicitly insufficient."
    input_schema = "InvestigationState"
    output_schema = "RootCauseHypothesis[]"

    def __init__(self, llm: LLMService | None = None) -> None:
        self.llm = llm or LLMService()

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        evidence = state.get("evidence") or []
        metrics = _finding(state, "metrics_findings")
        logs = _finding(state, "logs_findings")
        tracing = _finding(state, "tracing_findings")
        github = _finding(state, "github_findings")

        # Chronological timeline from real evidence timestamps only.
        timeline = sorted(
            (
                {
                    "timestamp": _as_timestamp(item.get("timestamp")),
                    "title": redact_secrets(str(item.get("description", ""))[:120]),
                    "description": redact_secrets(str(item.get("description", ""))[:400]),
                    "source": str(item.get("source", "")),
                    "evidence_id": str(item.get("evidence_id", "")),
                    "severity": "info",
                }
                for item in evidence
                if isinstance(item, dict)
            ),
            key=lambda entry: entry["timestamp"],
        )

        confirmed_sources = [
            name
            for name, finding in (
                ("metrics", metrics),
                ("logs", logs),
                ("traces", tracing),
                ("github", github),
            )
            if finding.get("supporting_evidence")
        ]
        hypotheses: list[dict[str, Any]] = []
        counter = list(metrics.get("missing_data", [])) + list(logs.get("missing_data", []))

        def add(hypothesis: str, explanation: str, evidence_refs: list[str], confidence: str) -> None:
            hypotheses.append(
                RootCauseHypothesis(
                    hypothesis=hypothesis,
                    explanation=explanation,
                    supporting_evidence=evidence_refs[:8],
                    counter_evidence=counter[:4] or [
                        "No contradictory evidence was available from the connected integrations."
                    ],
                    confidence=confidence,  # type: ignore[arg-type]
                ).model_dump(mode="json")
            )

        metric_ids = list(metrics.get("supporting_evidence") or [])
        log_ids = list(logs.get("supporting_evidence") or [])
        github_ids = list(github.get("supporting_evidence") or [])
        if metric_ids and log_ids:
            add(
                "A metric deviation coincides with application-level errors in the incident window.",
                "Prometheus and Loki both returned confirmed evidence during the investigation. "
                "This is correlation, not proof of causation.",
                metric_ids + log_ids,
                "Medium" if len(confirmed_sources) >= 3 else "Low",
            )
        elif metric_ids:
            add(
                "A metric deviation was observed for the affected service.",
                "Only metric evidence was confirmed; logs and traces could not corroborate it.",
                metric_ids,
                "Low",
            )
        elif log_ids:
            add(
                "Application-level errors were observed in the incident window.",
                "Only log evidence was confirmed; metric corroboration is unavailable.",
                log_ids,
                "Low",
            )
        if github_ids and (metric_ids or log_ids):
            add(
                "Recent repository activity may correlate with the onset of the incident.",
                "Read-only GitHub evidence exists alongside telemetry evidence. Timing correlation "
                "must be validated against deployment records before treating this as a cause.",
                github_ids + metric_ids + log_ids,
                "Low",
            )

        allowed_ids = [str(item.get("evidence_id", "")) for item in evidence if isinstance(item, dict)]
        if hypotheses:
            hypotheses = await self.llm.refine_hypotheses(hypotheses, allowed_ids)

        if len(confirmed_sources) >= 3:
            confidence = "Medium"
        elif len(confirmed_sources) == 2:
            confidence = "Low"
        elif confirmed_sources:
            confidence = "Low"
        else:
            confidence = "Insufficient evidence"

        facts = [str(item.get("description", "")) for item in evidence if isinstance(item, dict)]
        assumptions = [
            "Affected-service keywords were derived from the incident text and may need operator confirmation.",
            "Correlation between sources does not establish causation.",
        ]
        log_event(
            logger,
            "analysis.finished",
            timeline=len(timeline),
            hypotheses=len(hypotheses),
            confidence=confidence,
        )
        return {
            "incident_timeline": timeline,
            "root_cause_hypotheses": hypotheses,
            "confidence": confidence,
            "analysis_summary": (
                f"Correlated {len(confirmed_sources)} evidence sources ({', '.join(confirmed_sources) or 'none'})."
            ),
            "analysis_notes": {"facts": facts[:20], "assumptions": assumptions},
        }
