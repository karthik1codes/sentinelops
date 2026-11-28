"""API endpoint tests with mocked integration endpoints."""

from __future__ import annotations

import uuid

from backend.database.base import InvestigationRecord, RemediationRecord
from backend.database.session import get_session_factory


REQUEST = {
    "incident_description": "Elevated API error rate and latency after a deployment",
    "affected_service": "checkout-api",
    "severity": "high",
}


def test_health_is_public(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "SentinelOps"


def test_auth_fails_closed(client) -> None:
    response = client.get("/api/v1/investigations")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_viewer_cannot_create(client, viewer_headers) -> None:
    response = client.post("/api/v1/investigations", json=REQUEST, headers=viewer_headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_create_and_read_investigation(client, admin_headers) -> None:
    response = client.post("/api/v1/investigations", json=REQUEST, headers=admin_headers)
    assert response.status_code == 202, response.text
    data = response.json()
    investigation_id = data["investigation_id"]
    assert data["stream_url"].endswith("/stream")
    detail = client.get(f"/api/v1/investigations/{investigation_id}", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["affected_service"] == "checkout-api"
    assert client.get(f"/api/v1/investigations/{investigation_id}/evidence", headers=admin_headers).status_code == 200
    assert client.get(f"/api/v1/investigations/{investigation_id}/timeline", headers=admin_headers).status_code == 200
    assert client.get(f"/api/v1/investigations/{investigation_id}/agents", headers=admin_headers).status_code == 200


def test_consistent_not_found_error(client, admin_headers) -> None:
    response = client.get("/api/v1/investigations/does-not-exist", headers=admin_headers)
    assert response.status_code == 404
    assert "error" in response.json()


def test_validation_error_structure(client, admin_headers) -> None:
    response = client.post(
        "/api/v1/investigations",
        json={"incident_description": "too short", "affected_service": ""},
        headers=admin_headers,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_agents_endpoint_lists_seven_agents(client, admin_headers) -> None:
    response = client.get("/api/v1/agents", headers=admin_headers)
    assert response.status_code == 200
    names = [agent["name"] for agent in response.json()]
    assert len(names) == 7
    assert "sre_orchestrator" in names
    assert "remediation_agent" in names


def test_approval_records_decision_but_executes_nothing(client, admin_headers) -> None:
    factory = get_session_factory()
    investigation_id = str(uuid.uuid4())
    recommendation_id = str(uuid.uuid4())
    with factory() as session:
        session.add(
            InvestigationRecord(
                id=investigation_id,
                title="t",
                incident_description="A long enough incident description",
                affected_service="api",
                severity="medium",
                status="completed",
                execution_status="completed",
                confidence="Low",
                progress=1.0,
                time_range={},
                investigation_plan={},
                tool_availability={},
                findings={},
                errors=[],
            )
        )
        session.add(
            RemediationRecord(
                id=recommendation_id,
                investigation_id=investigation_id,
                title="Roll back deployment",
                payload={"title": "Roll back deployment"},
                status="proposed",
                auto_execute_allowed=False,
            )
        )
        session.commit()
    response = client.post(
        f"/api/v1/remediations/{recommendation_id}/approve", headers=admin_headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["executed"] is False
    assert body["recommendation"]["status"] == "approved"
    assert body["recommendation"]["auto_execute_allowed"] is False
    with factory() as session:
        record = session.get(RemediationRecord, recommendation_id)
        assert record is not None and record.status == "approved"
