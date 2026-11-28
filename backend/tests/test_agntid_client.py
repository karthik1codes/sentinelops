"""AgntID client unit tests with a mocked MCP session.

The mock is isolated and must never be interpreted as a live integration.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from integrations.agntid.client import AgntIDClient, classify_error
from integrations.agntid.exceptions import (
    AgntIDInvalidArguments,
    AgntIDNotConfigured,
)
from integrations.agntid.tool_registry import ToolRegistry

class FakeTool:
    def __init__(self, name: str, description: str, schema: dict[str, Any]) -> None:
        self.name = name
        self.description = description
        self.inputSchema = schema


SUCCESS_TEXT = '{"__agntid_execution_flow": {"status": "completed", "final_outcome": "success", "correlation_id": "corr-1", "steps": [{"step": "intent_parsing", "status": "passed"}]}, "__agntid_result": {"answer": "Found 2 dashboards", "approved_facts": ["Two dashboards matched."]}}'
DENIED_TEXT = 'Error executing tool grafana_search_dashboards: {"__agntid_execution_flow": {"error_code": "DECISION_CALL_LOW_CONFIDENCE", "client_message": "The request was denied by intent validation.", "steps": [{"step": "intent_parsing", "status": "denied"}]}}'


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.responses: dict[str, list[Any]] = {}

    async def initialize(self) -> None:
        return None

    async def list_tools(self) -> Any:
        return SimpleNamespace(
            tools=[
                FakeTool("grafana_search_dashboards", "search", {"required": ["query"]}),
                FakeTool("agntid_task_open", "open", {}),
                FakeTool("agntid_task_close", "close", {}),
            ]
        )

    async def call_tool(self, name: str, arguments: dict[str, Any], **_kwargs: Any) -> Any:
        self.calls.append((name, arguments))
        queue = self.responses.get(name, [])
        return queue.pop(0) if queue else SimpleNamespace(isError=False, content=[], structuredContent=None)


@pytest.fixture()
def fake_client(monkeypatch: pytest.MonkeyPatch) -> tuple[AgntIDClient, FakeSession]:
    session = FakeSession()

    @asynccontextmanager
    async def fake_streamable(_url: str, **_kwargs: Any):
        yield object(), object(), (lambda: None)

    monkeypatch.setattr("integrations.agntid.client.streamable_http_client", fake_streamable)

    class FakeCM:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *_args):
            return None

    monkeypatch.setattr("integrations.agntid.client.ClientSession", lambda *_a, **_k: FakeCM())
    monkeypatch.setattr(
        "integrations.agntid.client.httpx.AsyncClient",
        lambda **_k: FakeCM(),
    )
    return AgntIDClient(registry=ToolRegistry.from_yaml()), session


def test_classify_internal_none_callable() -> None:
    code, message, status, _cid, stages = classify_error(
        "Error executing tool grafana_list_datasources: 'NoneType' object is not callable",
        is_error=True,
    )
    assert code == "AGNTID_INTERNAL_INVOCATION_ERROR"
    assert "did not reach the upstream MCP server" in message
    assert stages == []  # fails before guardrail/intent/policy


def test_classify_intent_denial() -> None:
    code, message, status, _cid, stages = classify_error(DENIED_TEXT, is_error=True)
    assert code in {"POLICY_DENIED", "DECISION_CALL_LOW_CONFIDENCE"}
    assert "denied" in message.lower()
    assert stages[0]["status"] == "denied"
    assert status == "denied"


@pytest.mark.asyncio
async def test_call_tool_parses_success(fake_client: tuple[AgntIDClient, FakeSession]) -> None:
    client, session = fake_client
    await client.connect()
    session.responses["grafana_search_dashboards"] = [
        SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=SUCCESS_TEXT)], structuredContent=None)
    ]
    result = await client.call_tool(
        "grafana_search_dashboards", {"query": "api", "token": "glsa_fake_test_token_000000"}
    )
    assert result.ok is True
    assert result.correlation_id == "corr-1"
    assert "glsa_fake_test_token_000000" not in result.content_text


@pytest.mark.asyncio
async def test_call_tool_validates_arguments(fake_client: tuple[AgntIDClient, FakeSession]) -> None:
    client, _session = fake_client
    await client.connect()
    with pytest.raises(AgntIDInvalidArguments):
        await client.call_tool("grafana_search_dashboards", {})


@pytest.mark.asyncio
async def test_invoke_opens_and_closes_task(fake_client: tuple[AgntIDClient, FakeSession]) -> None:
    client, session = fake_client
    await client.list_tools()
    registry = client.registry
    assert registry is not None
    registry.register_discovered(["grafana_search_dashboards"])
    registry.approved_names.add("grafana.search_dashboards")
    session.responses["grafana_search_dashboards"] = [
        SimpleNamespace(isError=False, content=[SimpleNamespace(type="text", text=SUCCESS_TEXT)], structuredContent=None)
    ]
    result = await client.invoke(
        "grafana.search_dashboards", {"query": "api"}, prompt="Investigate checkout errors"
    )
    assert result.ok is True
    names = [name for name, _ in session.calls]
    assert names[0] == "agntid_task_open"
    assert names[1] == "grafana_search_dashboards"
    assert names[-1] == "agntid_task_close"
    call_args = dict(session.calls[1][1])
    assert "agntid_task_id" in call_args


@pytest.mark.asyncio
async def test_invoke_denied_when_not_approved(fake_client: tuple[AgntIDClient, FakeSession]) -> None:
    client, session = fake_client
    await client.list_tools()
    with pytest.raises(AgntIDNotConfigured):
        await client.invoke("grafana.search_dashboards", {"query": "api"}, prompt="x")
    assert session.calls == []
