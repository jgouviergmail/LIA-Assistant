"""An occurrence request never mutates a whole CalDAV resource, even on draft replay."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from src.core.content_source import content_source_binding
from src.core.tool_outcome import explicit_success
from src.domains.agents.draft_source import capture_source_target
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.tools import calendar_tools
from src.domains.agents.tools.calendar_draft_execution import (
    execute_event_delete_draft,
    execute_event_update_draft,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit
_EVENT: dict[str, object] = {
    "id": "series-uid",
    "summary": "Synthetic weekly event",
    "recurrence": ["RRULE:FREQ=WEEKLY"],
    "start": {"dateTime": "2027-01-04T09:00:00+01:00"},
    "end": {"dateTime": "2027-01-04T10:00:00+01:00"},
}


@pytest.fixture
def client() -> MagicMock:
    """Only the remote calendar is replaced; arguments and draft transport are real."""
    return MagicMock(
        connector_type=ConnectorType.APPLE_CALENDAR,
        close=AsyncMock(),
        credentials=ConnectorCredentials(access_token="unused", account_binding="synthetic"),
        get_event=AsyncMock(return_value=deepcopy(_EVENT)),
        update_event=AsyncMock(return_value=deepcopy(_EVENT)),
        delete_event=AsyncMock(return_value={}),
    )


def _bound(
    client: MagicMock, provider: ConnectorType = ConnectorType.APPLE_CALENDAR
) -> dict[str, object]:
    return {
        "calendar_id": "https://calendar.example.test/a/",
        "source_target": capture_source_target(
            client, provider, item_id="series-uid", container_id="https://calendar.example.test/a/"
        ).model_dump(mode="json"),
    }


@pytest.fixture
def external_accounts(client: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    credentials = ConnectorCredentials(access_token="unused", account_binding="synthetic")
    service = MagicMock(
        get_connector_credentials=AsyncMock(return_value=credentials),
        get_apple_credentials=AsyncMock(return_value=credentials),
    )
    deps = MagicMock(
        get_connector_service=AsyncMock(return_value=service),
        get_or_create_client=AsyncMock(return_value=client),
    )
    monkeypatch.setattr("src.domains.agents.tools.base.get_dependencies", lambda _: deps)
    monkeypatch.setattr(
        "src.domains.agents.calendar.draft_target.resolve_owner_calendar_id",
        AsyncMock(return_value="https://calendar.example.test/a/"),
    )
    monkeypatch.setattr(
        "src.domains.connectors.provider_resolver.resolve_active_connector",
        AsyncMock(return_value=ConnectorType.APPLE_CALENDAR),
    )
    monkeypatch.setattr(
        calendar_tools, "get_user_preferences", AsyncMock(return_value=("UTC", "en", "en_US"))
    )


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("scope", [None, "occurrence"])
@pytest.mark.usefixtures("external_accounts")
async def test_public_preview_refuses_an_unrepresentable_occurrence(
    client: MagicMock, operation: str, scope: str | None
) -> None:
    runtime = make_tool_runtime(
        user_id=uuid4(),
        state={},
        store=MagicMock(aget=AsyncMock(return_value=None), aput=AsyncMock()),
    )
    tool = (
        calendar_tools.update_event_tool
        if operation == "update"
        else calendar_tools.delete_event_tool
    )
    assert isinstance(tool, BaseTool)
    output = await tool.ainvoke(
        {
            "event_id": "series-uid",
            "calendar_id": "https://calendar.example.test/a/",
            "scope": scope,
            "runtime": runtime,
        }
    )

    assert isinstance(output, UnifiedToolOutput)
    assert not output.success
    assert output.error_code == "INVALID_INPUT"
    assert not output.registry_updates, "No confirmation card may promise a single occurrence."
    client.update_event.assert_not_awaited()
    client.delete_event.assert_not_awaited()


@contextmanager
def _resolving(client: MagicMock, provider: ConnectorType) -> Iterator[None]:
    with (
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, provider)),
        ),
        patch(
            "src.domains.connectors.preferences.owner_defaults.resolve_owner_calendar_id",
            AsyncMock(return_value="https://calendar.example.test/a/"),
        ),
    ):
        yield


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("scope", [None, "occurrence"])
async def test_confirmed_old_draft_refuses_current_series_without_mutating(
    client: MagicMock, operation: str, scope: str | None
) -> None:
    # An old card can say nothing about recurrence. Only a fresh provider read is authoritative.
    content: dict[str, object] = {"event_id": "series-uid", "current_event": {}, **_bound(client)}
    if scope is not None:
        content["scope"] = scope
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    with _resolving(client, ConnectorType.APPLE_CALENDAR):
        result = await callback(content, uuid4(), MagicMock())

    assert not explicit_success(result)
    assert result["error_code"] == "INVALID_INPUT"
    client.get_event.assert_awaited_once_with("series-uid", "https://calendar.example.test/a/")
    client.update_event.assert_not_awaited()
    client.delete_event.assert_not_awaited()


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("series", [True, False])
async def test_caldav_explicit_series_and_nonrepeating_event_remain_possible(
    client: MagicMock, operation: str, series: bool
) -> None:
    content: dict[str, object] = {"event_id": "series-uid", **_bound(client)}
    if series:
        content["scope"] = "series"
    else:
        client.get_event.return_value = {"id": "series-uid", "summary": "One event"}
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    with _resolving(client, ConnectorType.APPLE_CALENDAR):
        result = await callback(content, uuid4(), MagicMock())

    assert explicit_success(result)
    called = client.update_event if operation == "update" else client.delete_event
    called.assert_awaited_once()
    assert called.await_args is not None
    assert called.await_args.kwargs["event_id"] == "series-uid"


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("failure", [TimeoutError, asyncio.CancelledError])
async def test_unreadable_current_target_never_falls_through_to_mutation(
    client: MagicMock, operation: str, failure: type[BaseException]
) -> None:
    client.get_event.side_effect = failure
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    with _resolving(client, ConnectorType.APPLE_CALENDAR):
        with pytest.raises(failure):
            await callback({"event_id": "series-uid", **_bound(client)}, uuid4(), MagicMock())
    client.update_event.assert_not_awaited()
    client.delete_event.assert_not_awaited()


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize(
    "provider", [ConnectorType.GOOGLE_CALENDAR, ConnectorType.MICROSOFT_CALENDAR]
)
async def test_native_series_master_is_not_an_occurrence(
    client: MagicMock, operation: str, provider: ConnectorType
) -> None:
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    with _resolving(client, provider):
        result = await callback(
            {"event_id": "series-uid", **_bound(client, provider)}, uuid4(), MagicMock()
        )
    assert not explicit_success(result)
    assert result["error_code"] == "INVALID_INPUT"
    client.update_event.assert_not_awaited()
    client.delete_event.assert_not_awaited()


@pytest.mark.parametrize("changed", ["provider", "account", "calendar", "event", "legacy"])
async def test_confirmation_never_retargets_a_preview(client: MagicMock, changed: str) -> None:
    content: dict[str, object] = {
        "event_id": "series-uid",
        "calendar_id": "https://calendar.example.test/a/",
        "scope": "series",
        "source_target": {
            "provider": ConnectorType.APPLE_CALENDAR.value,
            "source_binding": content_source_binding(client),
            "container_id": "https://calendar.example.test/a/",
            "item_id": "series-uid",
        },
    }
    provider = ConnectorType.APPLE_CALENDAR
    if changed == "provider":
        provider = ConnectorType.GOOGLE_CALENDAR
    elif changed == "account":
        client.credentials = ConnectorCredentials(access_token="other", account_binding="other")
    elif changed == "calendar":
        content["calendar_id"] = "other@example.org"
    elif changed == "event":
        content["event_id"] = "other"
    else:
        content.pop("source_target")
    with _resolving(client, provider):
        result = await execute_event_delete_draft(content, uuid4(), MagicMock())
    assert not explicit_success(result)
    assert result["error_code"] == "STALE_STATE"
    client.get_event.assert_not_awaited()
    client.delete_event.assert_not_awaited()


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("scope", [None, "series"])
@pytest.mark.usefixtures("external_accounts")
async def test_public_preview_source_survives_checkpoint_and_default_calendar_change(
    client: MagicMock, operation: str, scope: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    if scope is None:
        client.get_event.return_value = {
            key: value for key, value in _EVENT.items() if key != "recurrence"
        }
    runtime = make_tool_runtime(
        user_id=uuid4(),
        state={},
        store=MagicMock(aget=AsyncMock(return_value=None), aput=AsyncMock()),
    )
    tool = (
        calendar_tools.update_event_tool
        if operation == "update"
        else calendar_tools.delete_event_tool
    )
    assert isinstance(tool, BaseTool)
    output = await tool.ainvoke({"event_id": "series-uid", "scope": scope, "runtime": runtime})
    assert isinstance(output, UnifiedToolOutput) and output.success
    assert output.metadata["requires_confirmation"] is True
    item = next(iter(output.registry_updates.values()))
    draft = Draft(type=DraftType(item.payload["draft_type"]), content=item.payload["content"])
    restored = Draft.model_validate_json(draft.model_dump_json())
    assert restored.content == draft.content
    source = restored.content["source_target"]
    assert source["provider"] == ConnectorType.APPLE_CALENDAR.value
    assert source["container_id"] == "https://calendar.example.test/a/"
    assert source["item_id"] == "series-uid"
    schema = tool.tool_call_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    assert "source_target" not in schema.model_json_schema()["properties"]
    changed_default = AsyncMock(
        side_effect=AssertionError("A confirmed address must not be resolved again")
    )
    monkeypatch.setattr(
        "src.domains.agents.calendar.draft_target.resolve_owner_calendar_id", changed_default
    )
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    with _resolving(client, ConnectorType.APPLE_CALENDAR):
        result = await callback(restored.content, uuid4(), MagicMock())
    assert explicit_success(result)
    changed_default.assert_not_awaited()
    call = (
        client.update_event.await_args if operation == "update" else client.delete_event.await_args
    )
    assert call is not None and call.kwargs["calendar_id"] == "https://calendar.example.test/a/"
