"""Audit trail for tool invocations and approval decisions."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from backend.core.logging import get_logger, log_event
from backend.core.security import redact_secrets
from backend.database.base import ToolExecutionAuditRecord

logger = get_logger("sentinelops.audit")


class AuditService:
    """Persist and log tool-execution metadata.

    Audit writes never abort an investigation: if the database is unavailable,
    the event is still emitted to the application log.
    """

    def __init__(self, session_factory: Any) -> None:
        self.session_factory = session_factory

    def record_tool_execution(self, record: dict[str, Any]) -> None:
        log_event(
            logger,
            "audit.tool_execution",
            tool=record.get("tool_name", ""),
            outcome=record.get("outcome", ""),
            error_code=record.get("error_code") or "-",
            correlation_id=record.get("correlation_id") or "-",
            duration_ms=record.get("duration_ms", 0),
        )
        try:
            session: Session = self.session_factory()
            try:
                session.add(
                    ToolExecutionAuditRecord(
                        investigation_id=record.get("investigation_id"),
                        tool_name=str(record.get("tool_name", "")),
                        server=str(record.get("server", "")),
                        outcome=str(record.get("outcome", "")),
                        error_code=record.get("error_code"),
                        correlation_id=record.get("correlation_id"),
                        duration_ms=int(record.get("duration_ms") or 0),
                        request_redacted=record.get("request_redacted") or {},
                        response_summary=redact_secrets(
                            str(record.get("response_summary", "")), max_length=2000
                        ),
                        timestamp=record.get("timestamp"),
                    )
                )
                session.commit()
            finally:
                session.close()
        except Exception as exc:  # noqa: BLE001
            log_event(logger, "audit.persistence_failed", error=redact_secrets(str(exc)))

    def record_approval(self, recommendation_id: str, principal: str, decision: str) -> None:
        """Log an approval decision. This never triggers execution."""
        log_event(
            logger,
            "audit.remediation_approval",
            recommendation_id=recommendation_id,
            principal=principal,
            decision=decision,
            execution="NOT_PERFORMED",
        )
