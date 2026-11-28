"""Tool catalogue with three independent status dimensions.

Discovery, operator approval and confirmed invocation are deliberately tracked
as separate facts. A mounted/discovered tool is never reported as executable,
and an approved tool is never reported as working, until an actual invocation
through AgntID succeeds.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from integrations.agntid.exceptions import AgntIDNotConfigured, AgntIDToolNotFound
from integrations.common.models import ToolInvocationResult

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "tools.yaml"


@dataclass(frozen=True)
class ToolSpec:
    canonical: str
    mcp_name: str
    group: str
    capability: str
    description: str = ""
    intent_template: str = ""
    read_only: bool = True
    known_issue: str | None = None
    verified_functional: bool = False

    def intent(self, prompt: str, **context: Any) -> str:
        values: dict[str, Any] = {"prompt": prompt, "service": context.get("service", "the service")}
        values.update(context)
        try:
            return self.intent_template.format(**values)
        except (KeyError, ValueError):
            # Always keep the trusted user prompt and explicit tool name so the
            # AgntID intent engine has enough signal to evaluate the request.
            return (
                f"Use the read-only tool {self.mcp_name} to gather evidence about "
                f"the incident described by the user: {prompt}"
            )


@dataclass
class ToolStatus:
    spec: ToolSpec
    discovered: bool = False
    approved: bool = False
    invocation_confirmed: bool = False
    last_error: str | None = None
    error_code: str | None = None
    last_attempt_at: datetime | None = None
    attempts: int = 0


@dataclass(frozen=True)
class Eligibility:
    allowed: bool
    reason: str
    notes: list[str] = field(default_factory=list)


class ToolRegistry:
    """Registry of configured tools and their live status."""

    def __init__(
        self,
        specs: Iterable[ToolSpec],
        approved_names: Iterable[str] = (),
        denied_patterns: Iterable[str] = (),
    ) -> None:
        self._specs: dict[str, ToolSpec] = {spec.canonical: spec for spec in specs}
        self._by_mcp_name: dict[str, str] = {spec.mcp_name: spec.canonical for spec in specs}
        self.approved_names = {name.strip() for name in approved_names if name.strip()}
        self.denied_patterns = tuple(denied_patterns)
        self._status: dict[str, ToolStatus] = {
            key: ToolStatus(spec=spec) for key, spec in self._specs.items()
        }

    @classmethod
    def from_yaml(
        cls,
        path: str | Path = DEFAULT_CONFIG,
        approved_names: Iterable[str] = (),
    ) -> "ToolRegistry":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        specs = [
            ToolSpec(
                canonical=item["canonical"],
                mcp_name=item["mcp_name"],
                group=item["group"],
                capability=item.get("capability", item["group"]),
                description=item.get("description", ""),
                intent_template=item.get("intent_template", ""),
                read_only=bool(item.get("read_only", True)),
                known_issue=item.get("known_issue"),
                verified_functional=bool(item.get("verified_functional", False)),
            )
            for item in data.get("tools", [])
        ]
        return cls(specs, approved_names, data.get("denied_tool_patterns", []))

    def canonical_from_mcp(self, name: str) -> str | None:
        return self._by_mcp_name.get(name)

    def register_discovered(self, names: Iterable[str]) -> list[str]:
        """Record which configured tools AgntID actually exposed."""
        matched: list[str] = []
        for name in names:
            canonical = self.canonical_from_mcp(name)
            if canonical is None and name in self._specs:
                canonical = name
            if canonical is not None:
                self._status[canonical].discovered = True
                matched.append(canonical)
        return matched

    def specs(self, group: str | None = None) -> list[ToolSpec]:
        return [s for s in self._specs.values() if group is None or s.group == group]

    def status(self, canonical: str) -> ToolStatus:
        if canonical not in self._status:
            raise AgntIDToolNotFound(f"Tool '{canonical}' is not registered")
        status = self._status[canonical]
        status.approved = (
            canonical in self.approved_names or status.spec.mcp_name in self.approved_names
        )
        return status

    def eligibility(self, canonical: str) -> Eligibility:
        """Check every precondition before a tool call is attempted."""
        if canonical not in self._status:
            return Eligibility(False, "TOOL_NOT_REGISTERED")
        status = self.status(canonical)
        spec = status.spec
        notes: list[str] = []
        if not spec.read_only or any(
            fnmatch.fnmatch(spec.mcp_name, pattern) for pattern in self.denied_patterns
        ):
            return Eligibility(False, "WRITE_TOOL_DENIED")
        if not status.discovered:
            return Eligibility(False, "TOOL_NOT_DISCOVERED")
        if not status.approved:
            return Eligibility(False, "TOOL_NOT_APPROVED")
        if spec.known_issue:
            notes.append(spec.known_issue)
        return Eligibility(True, "ALLOWED", notes)

    def require_eligible(self, canonical: str) -> ToolSpec:
        result = self.eligibility(canonical)
        if not result.allowed:
            raise AgntIDNotConfigured(f"Tool '{canonical}' is not callable: {result.reason}")
        return self._specs[canonical]

    def record_invocation(self, canonical: str, result: ToolInvocationResult) -> None:
        status = self.status(canonical)
        status.attempts += 1
        status.last_attempt_at = result.timestamp
        status.invocation_confirmed = bool(result.ok)
        status.error_code = result.error_code
        status.last_error = None if result.ok else (result.error_message or result.error_code)

    def group_status(self, group: str) -> dict[str, Any]:
        """Summarise discovery / approval / invocation for one integration."""
        statuses = [self.status(s.canonical) for s in self.specs(group)]
        discovered = [s.spec.canonical for s in statuses if s.discovered]
        approved = [s.spec.canonical for s in statuses if s.approved and s.discovered]
        confirmed = [s.spec.canonical for s in statuses if s.invocation_confirmed]
        errors = [
            f"{s.spec.canonical}: {s.error_code or s.last_error}"
            for s in statuses
            if s.last_error
        ]
        notes = [
            f"{s.spec.canonical}: {s.spec.known_issue}"
            for s in statuses
            if s.spec.known_issue
        ]
        if confirmed:
            state = "connected"
        elif discovered or approved:
            state = "degraded"
        else:
            state = "disconnected"
        return {
            "state": state,
            "tools_discovered": discovered,
            "tools_approved": approved,
            "tools_invocation_confirmed": confirmed,
            "errors": errors,
            "notes": notes,
            "attempts": sum(s.attempts for s in statuses),
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            canonical: {
                "mcp_name": s.spec.mcp_name,
                "group": s.spec.group,
                "discovered": s.discovered,
                "approved": s.approved,
                "invocation_confirmed": s.invocation_confirmed,
                "last_error": s.last_error,
                "error_code": s.error_code,
                "attempts": s.attempts,
            }
            for canonical, s in self._status.items()
        }
