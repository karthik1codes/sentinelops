"""Environment-driven application settings.

All secrets, endpoints and model choices come from environment variables.
Nothing in this module contains a real credential.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration loaded from the environment (or a local .env)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: Literal["development", "staging", "production"] = "development"
    app_name: str = "SentinelOps"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8001
    log_level: str = "INFO"

    # Persistence
    database_url: str = "postgresql+psycopg://sentinelops:sentinelops@localhost:5432/sentinelops"

    # Language model (optional enrichment only)
    llm_provider: str = "openai"
    openai_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 30.0

    # AgntID — mandatory MCP gateway
    agntid_mcp_url: str = "http://localhost:8082/mcp"
    agntid_runtime_url: str = "http://localhost:8080"
    agntid_timeout_seconds: float = 30.0
    agntid_max_retries: int = 1
    agntid_approved_tools: str = ""

    # Upstream integration configuration (used by MCP servers, NOT by us directly)
    grafana_url: str = ""
    grafana_service_account_token: str = ""
    github_mcp_url: str = ""
    github_token: str = ""
    github_default_repository: str = ""

    # Daytona (optional)
    daytona_api_key: str = ""
    daytona_api_url: str = ""

    # Security
    sentinelnops_api_keys: str = ""  # deprecated spelling kept for compatibility
    sentinelops_api_keys: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    rate_limit_per_minute: int = 120
    demo_mode: bool = True

    # Orchestration bounds — prevent infinite loops and runaway agents
    agent_timeout_seconds: float = 120.0
    graph_recursion_limit: int = 40
    max_steps_per_investigation: int = 60

    @field_validator("agntid_approved_tools")
    @classmethod
    def _strip_approved(cls, value: str) -> str:
        return value.strip()

    @property
    def approved_tool_names(self) -> set[str]:
        """Operator-approved tool names (comma separated env value)."""
        return {part.strip() for part in self.agntid_approved_tools.split(",") if part.strip()}

    @property
    def api_key_roles(self) -> dict[str, str]:
        """Parse ``key:role,key:role`` into a mapping.

        A demo role mapping is only accepted when ``demo_mode`` is enabled;
        production deployments must supply their own keys.
        """
        raw = self.sentinelops_api_keys or self.sentinelnops_api_keys
        roles: dict[str, str] = {}
        for entry in raw.split(","):
            entry = entry.strip()
            if not entry or ":" not in entry:
                continue
            key, role = entry.split(":", 1)
            key, role = key.strip(), role.strip().lower()
            if key and role in {"viewer", "analyst", "admin"}:
                roles[key] = role
        if not roles and self.app_env != "development":
            return {}
        return roles

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def llm_configured(self) -> bool:
        return bool(self.openai_api_key and self.llm_model)

    @property
    def daytona_configured(self) -> bool:
        return bool(self.daytona_api_key and self.daytona_api_url)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a process-wide settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Reset cached settings (used by tests after monkeypatching env)."""
    get_settings.cache_clear()
