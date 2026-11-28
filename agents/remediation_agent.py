"""Remediation Planning Agent — recommend only, never execute."""

from __future__ import annotations

from typing import Any

from backend.core.logging import get_logger, log_event
from backend.schemas.evidence import RemediationRecommendation
from agents._base import load_prompt

logger = get_logger("sentinelops.remediation_agent")


class RemediationPlanningAgent:
    name = "remediation_agent"
    role = "Generate safe, approval-gated remediation recommendations."
    system_prompt = load_prompt("remediation_agent")
    tool_allowlist: list[str] = []
    stopping_condition = (
        "Recommendations include risks, validation, rollback and explicit approval requirement."
    )
    input_schema = "InvestigationState"
    output_schema = "RemediationRecommendation[]"

    SAFETY_POLICY = (
        "No infrastructure-changing operation is executed. Every recommendation requires "
        "explicit human approval and separate AgntID authorization."
    )

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        evidence = state.get("evidence") or []
        hypotheses = state.get("root_cause_hypotheses") or []
        metrics = state.get("metrics_findings") or {}
        logs = state.get("logs_findings") or {}
        github = state.get("github_findings") or {}
        service = state.get("affected_service", "the affected service")
        recommendations: list[dict[str, Any]] = []

        def add(title: str, description: str, risk: str, impact: str,
                prerequisites: list[str], rollback: list[str], validation: list[str]) -> None:
            recommendations.append(
                RemediationRecommendation(
                    title=title,
                    description=description,
                    risk_level=risk,  # type: ignore[arg-type]
                    expected_impact=impact,
                    prerequisites=prerequisites,
                    approval_required=True,
                    auto_execute_allowed=False,
                    rollback_plan=rollback,
                    validation_steps=validation,
                ).model_dump(mode="json")
            )

        if github.get("supporting_evidence"):
            add(
                f"Review and, if justified, roll back the most recent change to {service}",
                "Read-only GitHub evidence shows recent repository activity near the incident. "
                "A human must first confirm the change was deployed before any rollback.",
                "high",
                "Could remove a faulty change; may also remove a wanted fix.",
                ["Confirm deployed version", "Verify rollback target", "Obtain change-owner approval"],
                ["Redeploy the previously confirmed version", "Re-apply the original configuration"],
                ["Compare error rate before and after", "Confirm service health checks pass"],
            )
        if metrics.get("supporting_evidence"):
            add(
                f"Investigate and adjust capacity for {service}",
                "Metric evidence was returned for the affected service. Confirm the signal with "
                "an operator before changing capacity or limits.",
                "medium",
                "May reduce resource-pressure symptoms if the confirmed metric indicates saturation.",
                ["Confirm the metric and its threshold", "Check current autoscaling policy"],
                ["Restore previous resource limits", "Restore previous replica count"],
                ["Watch latency and error rate for 15 minutes", "Confirm no new saturation alerts"],
            )
        if logs.get("supporting_evidence"):
            add(
                "Apply a targeted fix for the confirmed error pattern",
                "Log evidence contains a repeated error pattern. Any code change must be reviewed "
                "and deployed through the normal approved pipeline.",
                "medium",
                "May remove the repeated error once the underlying defect is confirmed.",
                ["Identify owning team", "Reproduce in a test environment"],
                ["Revert the change through the approved pipeline"],
                ["Re-run the failing scenario", "Confirm the error pattern stops appearing"],
            )
        add(
            "Collect additional evidence before acting",
            "Where telemetry or integration data is missing, gather the missing evidence instead "
            "of guessing. This is a low-risk diagnostic action only.",
            "low",
            "Improves confidence without changing production state.",
            ["Operator access to the affected systems"],
            ["No production change to roll back"],
            ["Confirm missing tools are approved and invocable through AgntID"],
        )
        for item in recommendations:
            item["approval_required"] = True
            item["auto_execute_allowed"] = False
        log_event(logger, "remediation.finished", count=len(recommendations))
        return {
            "remediation_recommendations": recommendations,
            "remediation_policy": self.SAFETY_POLICY,
        }
