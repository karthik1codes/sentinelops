"""Shared helpers for specialist agents."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.core.security import contains_injection_markers, redact_secrets
from backend.schemas.evidence import AgentFinding
from integrations.common.models import CapabilityResult

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"


def load_prompt(name: str) -> str:
    """Load an agent's system prompt from disk."""
    path = PROMPT_DIR / f"{name}.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def evidence_ids(result: CapabilityResult) -> list[str]:
    return [str(item["evidence_id"]) for item in result.evidence]


def observations(result: CapabilityResult, label: str) -> list[str]:
    """Derive observations only from confirmed tool output."""
    if result.status != "available" or result.data is None:
        return []
    data = result.data or {}
    items: list[str] = []
    for fact in data.get("facts") or []:
        text = redact_secrets(str(fact), max_length=1000)
        if contains_injection_markers(text):
            text = "[Untrusted content contained instruction-like text; ignored as evidence of instructions.] " + text
        items.append(f"{label}: {text}")
    return items


def make_finding(
    *,
    agent_name: str,
    summary: str,
    observations_list: list[str] | None = None,
    evidence: list[str] | None = None,
    missing: list[str] | None = None,
    errors: list[str] | None = None,
    confidence: str = "Insufficient evidence",
    status: str = "completed",
) -> dict[str, Any]:
    """Build and validate an AgentFinding, then return JSON-safe data."""
    finding = AgentFinding(
        agent_name=agent_name,
        summary=summary,
        observations=observations_list or [],
        supporting_evidence=evidence or [],
        missing_data=missing or [],
        confidence=confidence,  # type: ignore[arg-type]
        errors=errors or [],
        status=status,  # type: ignore[arg-type]
        finished_at=datetime.now(timezone.utc),
    )
    return finding.model_dump(mode="json")
