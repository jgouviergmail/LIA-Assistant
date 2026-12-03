"""The unified calendar callable reads its public arguments through both execution modes."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.store.memory import InMemoryStore

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import get_events_catalogue_manifest
from src.domains.agents.effects import runtime as effect_runtime
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.models import create_initial_state
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.tools import calendar_tools, tool_registry
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.llm_config.jev_settings import JevSnapshot
from tests.helpers.runtime_context import make_runtime_context, make_tool_runtime
from tests.unit.domains.agents.nodes.react_execution_harness import execution_graph

pytestmark = pytest.mark.unit
_NOW = datetime(2027, 1, 4, 12, tzinfo=UTC)
_EVENT = {
    "id": "event-1",
    "summary": "Synthetic meeting",
    "start": {"dateTime": "2027-01-04T13:00:00+00:00"},
    "end": {"dateTime": "2027-01-04T14:00:00+00:00"},
}


@pytest.fixture
def calendar(monkeypatch: pytest.MonkeyPatch) -> Iterator[MagicMock]:
    credentials = ConnectorCredentials(access_token="unused", account_binding="synthetic")
    client = MagicMock(
        connector_type=ConnectorType.GOOGLE_CALENDAR,
        credentials=credentials,
        get_event=AsyncMock(return_value=_EVENT),
        list_events=AsyncMock(return_value={"items": [_EVENT], "truncated": False}),
        list_events_window=AsyncMock(return_value={"events": [_EVENT], "truncated": False}),
        list_calendars=AsyncMock(
            return_value={"items": [{"id": "wanted@example.org", "summary": "Wanted"}]}
        ),
    )
    deps = MagicMock(
        get_connector_service=AsyncMock(
            return_value=MagicMock(get_connector_credentials=AsyncMock(return_value=credentials))
        ),
        get_or_create_client=AsyncMock(return_value=client),
    )
    monkeypatch.setattr("src.domains.agents.tools.base.get_dependencies", lambda _: deps)
    monkeypatch.setattr(
        "src.domains.connectors.provider_resolver.resolve_active_connector",
        AsyncMock(return_value=client.connector_type),
    )
    monkeypatch.setattr(
        "src.domains.connectors.preferences.owner_defaults.resolve_owner_calendar_id",
        AsyncMock(return_value="default@example.org"),
    )
    monkeypatch.setattr(
        "src.domains.agents.calendar.draft_target.resolve_owner_calendar_id",
        AsyncMock(return_value="default@example.org"),
    )
    monkeypatch.setattr(
        calendar_tools, "get_user_preferences", AsyncMock(return_value=("UTC", "en", "en_US"))
    )
    monkeypatch.setattr(
        "src.domains.agents.tools.runtime_helpers.get_user_preferences",
        AsyncMock(return_value=("UTC", "en", "en_US")),
    )
    monkeypatch.setattr(calendar_tools, "now_utc", lambda: _NOW)
    monkeypatch.setattr(
        "src.domains.agents.services.qualification.service.load_jev_snapshot",
        AsyncMock(return_value=JevSnapshot(requested=False, readiness="ready")),
    )
    monkeypatch.setattr(
        "src.domains.agents.context.store.get_tool_context_store",
        AsyncMock(return_value=InMemoryStore()),
    )
    registry = AgentRegistry()
    registry.register_tool_manifest(get_events_catalogue_manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    assert isinstance(calendar_tools.get_events_tool, BaseTool)
    tool_registry.register_external_tool(calendar_tools.get_events_tool.model_copy())
    effect_runtime.reset_policy_cache()
    token = request_tool_manifests_ctx.set([get_events_catalogue_manifest])
    try:
        with treatment_collector():
            yield client
    finally:
        request_tool_manifests_ctx.reset(token)
        effect_runtime.reset_policy_cache()


@pytest.mark.parametrize("mode", ["single", "batch", "query", "list"])
async def test_registered_unified_tool_reaches_the_requested_calendar(
    calendar: MagicMock, mode: str
) -> None:
    tool = tool_registry.get_tool("get_events_tool")
    assert tool is not None
    args: dict[str, object] = {"calendar_id": "wanted@example.org"}
    if mode == "single":
        args["event_id"] = "event-1"
    elif mode == "batch":
        args["event_ids"] = ["event-1", "event-2"]
    else:
        args.update(days_ahead=2, time_max="2027-02-01T00:00:00+00:00")
        if mode == "query":
            args["query"] = "Synthetic"
    args["runtime"] = make_tool_runtime(user_id=uuid4(), state={}, store=InMemoryStore())
    output = await tool.ainvoke(args)
    assert isinstance(output, UnifiedToolOutput) and output.success
    if mode in {"single", "batch"}:
        assert calendar.get_event.await_count == (1 if mode == "single" else 2)
        assert all(
            call.kwargs["calendar_id"] == "wanted@example.org"
            for call in calendar.get_event.await_args_list
        )
    elif mode == "query":
        call = calendar.list_events_window.await_args
        assert call is not None
        assert call.args[:3] == (
            "wanted@example.org",
            _NOW.isoformat(),
            "2027-01-06T12:00:00+00:00",
        )
    else:
        call = calendar.list_events.await_args
        assert call is not None
        assert call.kwargs["calendar_id"] == "wanted@example.org"
        assert call.kwargs["time_max"] == "2027-01-06T12:00:00+00:00"


async def test_real_react_reuses_then_refreshes_the_registered_calendar_read(
    calendar: MagicMock,
) -> None:
    owner = uuid4()
    context = make_runtime_context(user_id=owner, execution_mode="react")
    graph = execution_graph()
    prior_cache = None
    for index, refresh in enumerate((False, False, True)):
        state = create_initial_state(owner, session_id="calendar-flow", run_id="calendar-flow")
        args: dict[str, object] = {"event_id": "event-1", "calendar_id": "wanted@example.org"}
        if refresh:
            args["force_refresh"] = True
        state["messages"] = [
            AIMessage(
                content="",
                tool_calls=[{"name": "get_events_tool", "id": f"read-{index}", "args": args}],
            )
        ]
        state["react_tool_names"] = ["get_events_tool"]
        state["react_hitl_map"] = {"get_events_tool": False}
        state["react_iteration"] = 1
        if prior_cache is not None:
            state["react_read_results"] = prior_cache
        result = await graph.ainvoke(state, context=context)
        answers = [message for message in result["messages"] if isinstance(message, ToolMessage)]
        assert len(answers) == 1 and answers[0].status == "success"
        assert calendar.get_event.await_count == (2 if refresh else 1)
        prior_cache = result["react_read_results"]
        assert bool(prior_cache) is not refresh


@pytest.mark.parametrize("days", [10**30, -(10**30)])
async def test_unrepresentable_relative_window_is_typed_without_a_provider_read(
    calendar: MagicMock, days: int
) -> None:
    tool = tool_registry.get_tool("get_events_tool")
    assert tool is not None
    output = await tool.ainvoke(
        {
            "days_ahead": days,
            "runtime": make_tool_runtime(user_id=uuid4(), state={}, store=InMemoryStore()),
        }
    )
    assert isinstance(output, UnifiedToolOutput) and not output.success
    assert output.error_code == "INVALID_INPUT"
    calendar.list_events.assert_not_awaited()
    calendar.list_events_window.assert_not_awaited()
