"""Evidence/report schema validation tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend.schemas.evidence import (
    AgentFinding,
    EvidenceItem,
    RemediationRecommendation,
    RootCauseHypothesis,
)
from backend.schemas.investigation import InvestigationRequest
from backend.schemas.report import IncidentReport


def test_evidence_item_requires_reference() -> None:
    item = EvidenceItem(
        evidence_id="ev-1",
        source="grafana",
        tool_name="grafana.search_dashboards",
        timestamp=datetime.now(timezone.utc),
        description="Dashboard search returned no results.",
        raw_reference="Grafana dashboard search for 'api' returned 0 results.",
    )
    assert item.confidence == "Medium"
    with pytest.raises(ValidationError):
        EvidenceItem(
            evidence_id="ev-2",
            source="grafana",
            tool_name="f",
            timestamp=datetime.now(timezone.utc),
            description="   ",
            raw_reference="x",
        )


def test_remediation_can_never_auto_execute() -> None:
    with pytest.raises(ValidationError):
        RemediationRecommendation(title="Restart", description="x", auto_execute_allowed=True)
    rec = RemediationRecommendation(title="Restart", description="x")
    assert rec.approval_required is True
    assert rec.auto_execute_allowed is False


def test_hypothesis_always_records_counter_evidence() -> None:
    h = RootCauseHypothesis(hypothesis="h", explanation="e")
    assert h.counter_evidence


def test_investigation_request_validates_window() -> None:
    with pytest.raises(ValidationError):
        InvestigationRequest(
            incident_description="A valid long enough description",
            affected_service="api",
            start_time=datetime(2026, 1, 2, tzinfo=timezone.utc),
            end_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )


def test_report_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        IncidentReport(
            incident_id="x",
            title="t",
            severity="high",
            summary="s",
            created_at=datetime.now(timezone.utc),
            fabricated_metric=42,  # type: ignore[call-arg]
        )


def test_agent_finding_defaults_to_insufficient() -> None:
    finding = AgentFinding(agent_name="metrics_agent", summary="unavailable")
    assert finding.confidence == "Insufficient evidence"
    assert finding.status == "completed"
