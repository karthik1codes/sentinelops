"""AgntID-specific exceptions.

Tool-level failures are normally returned as ``ToolInvocationResult`` so that
agents can degrade gracefully; these exceptions cover transport and client
contract failures that prevent any tool call from being made.
"""

from __future__ import annotations


class AgntIDError(Exception):
    """Base class for AgntID adapter errors."""


class AgntIDUnavailable(AgntIDError):
    """Runtime could not be reached or the MCP handshake failed."""


class AgntIDTimeout(AgntIDError):
    """An operation exceeded its configured deadline."""


class AgntIDPolicyDenied(AgntIDError):
    """AgntID denied the operation (intent or policy stage)."""

    def __init__(self, message: str, *, code: str = "POLICY_DENIED") -> None:
        super().__init__(message)
        self.code = code


class AgntIDToolNotFound(AgntIDError):
    """The requested tool was not discovered from the runtime."""


class AgntIDInvalidArguments(AgntIDError):
    """Arguments failed local validation against the discovered schema."""


class AgntIDNotConfigured(AgntIDError):
    """Required operator approval or configuration is missing."""
