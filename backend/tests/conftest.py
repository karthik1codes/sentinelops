"""Shared test fixtures: isolated SQLite DB, mock integration endpoints.

Mocks here are strictly for automated tests and are never presented as live
integration results.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Configure environment before importing application modules.
_tmp_dir = tempfile.mkdtemp(prefix="sentinelops-tests-")
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp_dir) / 'test.db'}"
os.environ["SENTINELOPS_API_KEYS"] = "test-admin:admin,test-viewer:viewer"
os.environ["AGNTID_MCP_URL"] = "http://mock-agntid.invalid/mcp"
os.environ["AGNTID_RUNTIME_URL"] = "http://mock-agntid.invalid:1"
os.environ["AGNTID_TIMEOUT_SECONDS"] = "1"
os.environ["AGENT_TIMEOUT_SECONDS"] = "5"
os.environ["LLM_PROVIDER"] = "openai"
os.environ["OPENAI_API_KEY"] = ""

from backend.core.config import reset_settings_cache  # noqa: E402
from backend.database.base import Base  # noqa: E402
from backend.database.session import get_db, get_engine, reset_database_state  # noqa: E402

reset_settings_cache()
reset_database_state()
Base.metadata.create_all(get_engine())

from backend.main import app  # noqa: E402
from backend.api.deps import reset_service  # noqa: E402
from backend.services.integration_service import reset_registry  # noqa: E402


def _override_get_db():
    from backend.database.session import get_session_factory

    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


app.dependency_overrides[get_db] = _override_get_db
reset_service()
reset_registry()


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    return {"X-API-Key": "test-admin"}


@pytest.fixture()
def viewer_headers() -> dict[str, str]:
    return {"X-API-Key": "test-viewer"}
