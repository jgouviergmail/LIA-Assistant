"""Creation and RSVP confirmations retain the source the actual preview selected."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.i18n_draft_refusals import get_draft_refusal_message
from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.effects import runtime as effect_runtime
from src.domains.agents.effects.runtime import ClaimTicket
from src.domains.agents.services import (
    draft_executor,
    draft_executor_registry,
    draft_executor_types,
)
from src.domains.agents.tools.calendar_answer_tools import RespondToEventTool
from src.domains.agents.tools.calendar_draft_execution import (
    execute_event_answer_draft,
    execute_event_draft,
)
from src.domains.agents.tools.calendar_tools import CreateEventDraftTool
from src.domains.connectors.clients.google_calendar_client import GoogleCalendarClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit


def _client(binding: str = "preview-account") -> GoogleCalendarClient:
    return GoogleCalendarClient(
        uuid4(),
        ConnectorCredentials(
            access_token="synthetic",
            refresh_token="unused",
            account_binding=binding,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
        MagicMock(),
    )


async def _preview(client: GoogleCalendarClient, kind: str) -> dict[str, object]:
    tool = CreateEventDraftTool() if kind == "event" else RespondToEventTool()
    with (
        patch(
            "src.domains.agents.calendar.draft_target.resolve_owner_calendar_id",
            AsyncMock(return_value="primary"),
        ),
        patch(
            "src.domains.agents.calendar.draft_target.configured_owner_container",
            AsyncMock(return_value=None),
        ),
        patch.object(
            client,
            "list_calendars",
            AsyncMock(return_value={"items": [{"id": "preview@example.test", "primary": True}]}),
        ),
        patch.object(
            client,
            "get_event",
            AsyncMock(
                return_value={
                    "id": "invitation",
                    "summary": "Synthetic",
                    "attendees": [{"self": True, "responseStatus": "needsAction"}],
                }
            ),
        ),
        patch(
            "src.domains.agents.tools.calendar_tools.resolve_recipients_to_emails",
            AsyncMock(return_value=[]),
        ),
    ):
        raw = await tool.execute_api_call(
            client,
            client.user_id,
            summary="Synthetic",
            start_datetime="2027-01-04T09:00:00",
            end_datetime="2027-01-04T10:00:00",
            timezone="Europe/Paris",
            event_id="invitation",
            response="accepted",
        )
        output = tool.format_registry_response(raw)
    item = next(iter(output.registry_updates.values()))
    content = item.payload.get("content")
    assert isinstance(content, dict)
    return content


@pytest.mark.parametrize("kind", ["event", "event_answer"])
async def test_preview_and_confirmation_keep_the_concrete_calendar(kind: str) -> None:
    client = _client()
    content = await _preview(client, kind)
    source = content.get("source_target")
    assert isinstance(source, dict) and source["container_id"] == "preview@example.test"
    assert ("item_id" in source) == (kind == "event_answer")
    operation = execute_event_draft if kind == "event" else execute_event_answer_draft
    create, answer = AsyncMock(return_value={"id": "created"}), AsyncMock()
    reread = AsyncMock(side_effect=AssertionError("Confirmation must not reread preferences"))
    with (
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, client.connector_type)),
        ),
        patch("src.domains.agents.calendar.draft_target.resolve_owner_calendar_id", reread),
        patch("src.domains.agents.calendar.draft_target.configured_owner_container", reread),
        patch.object(client, "create_event", create),
        patch.object(client, "respond_to_event", answer),
    ):
        result = await operation(content, client.user_id, object())
    assert result["success"] is True
    if kind == "event":
        assert create.await_args is not None
        assert create.await_args.kwargs["calendar_id"] == "preview@example.test"
        answer.assert_not_awaited()
    else:
        answer.assert_awaited_once_with(
            "invitation", "accepted", "preview@example.test", comment=None
        )
        create.assert_not_awaited()


@pytest.mark.parametrize("kind", ["event", "event_answer"])
@pytest.mark.parametrize("changed", ["account", "provider", "container", "missing"])
async def test_changed_source_refuses_before_any_external_act(kind: str, changed: str) -> None:
    client = _client()
    content = await _preview(client, kind)
    provider = client.connector_type
    if changed == "account":
        client = _client("other-account")
    elif changed == "provider":
        provider = ConnectorType.MICROSOFT_CALENDAR
    elif changed == "container":
        content["calendar_id"] = "other@example.test"
    else:
        content.pop("source_target", None)
    create, answer = AsyncMock(return_value={"id": "created"}), AsyncMock(return_value=None)
    operation = execute_event_draft if kind == "event" else execute_event_answer_draft
    with (
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, provider)),
        ),
        patch.object(client, "create_event", create),
        patch.object(client, "respond_to_event", answer),
    ):
        with pytest.raises(SourceTargetChangedError):
            await operation(content, client.user_id, object())
    create.assert_not_awaited()
    answer.assert_not_awaited()


@pytest.mark.parametrize("language", ["en", "fr", "de", "es", "it", "zh-CN"])
async def test_missing_destination_is_a_failed_dispatcher_claim_and_translated_card(
    language: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client()
    registry: dict[str, draft_executor_types.ExecutorFn] = {}
    for module in (draft_executor, draft_executor_types, draft_executor_registry):
        monkeypatch.setattr(module, "EXECUTOR_REGISTRY", registry)
    draft_executor_types.register_executor("event", execute_event_draft)
    ledger = MagicMock(
        claim=AsyncMock(return_value=ClaimTicket(uuid4(), uuid4())), close=AsyncMock()
    )
    monkeypatch.setattr(effect_runtime, "_LEDGER", ledger)
    monkeypatch.setattr(
        "src.domains.connectors.provider_resolver.resolve_client_for_category",
        AsyncMock(return_value=(client, client.connector_type)),
    )
    create, sync = AsyncMock(), AsyncMock()
    monkeypatch.setattr(client, "create_event", create)
    monkeypatch.setattr(draft_executor, "_sync_tcm_after_draft_execution", sync)
    with installed_runtime_context(user_id=client.user_id, deps=object()):
        result = await draft_executor.execute_draft_if_confirmed(
            {
                "action": "confirm",
                "draft_id": "old",
                "draft_type": "event",
                "draft_content": {"calendar_id": "preview@example.test"},
            },
            {"configurable": {"thread_id": "synthetic"}},
            "source-proof",
            language,
        )
    assert result is not None and result.success is False
    assert result.result_data == {"success": False, "error_code": "STALE_STATE"}
    assert result.error == get_draft_refusal_message("STALE_STATE", language)
    assert result.error != get_draft_refusal_message(None, language)
    create.assert_not_awaited()
    sync.assert_not_awaited()
    assert ledger.close.await_args is not None
    assert ledger.close.await_args.kwargs["outcome"].succeeded is False
