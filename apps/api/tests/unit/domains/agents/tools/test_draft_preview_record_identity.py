"""A confirmation describes the exact requested record, never an unrelated read."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.tool_outcome import error_code_of, explicit_success
from src.domains.agents.draft_source import (
    SourceTarget,
    SourceTargetChangedError,
    capture_source_target,
)
from src.domains.agents.tools import email_files
from src.domains.agents.tools.calendar_answer_tools import RespondToEventTool
from src.domains.agents.tools.calendar_draft_execution import (
    execute_event_delete_draft,
    execute_event_update_draft,
)
from src.domains.agents.tools.calendar_tools import DeleteEventDraftTool, UpdateEventDraftTool
from src.domains.agents.tools.emails_tools import (
    DeleteEmailDraftTool,
    ForwardEmailDraftTool,
    ReplyEmailDraftTool,
)
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.agents.tools.file_share_tools import ShareFileTool, execute_file_share_draft
from src.domains.agents.tools.mailbox_draft_send_tools import (
    FIELD_DIGEST,
    SendMailboxDraftTool,
    execute_mailbox_draft_send_draft,
    live_digest,
)
from src.domains.connectors import provider_resolver
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from tests.helpers.draft_sources import opened_source, source_client

pytestmark = pytest.mark.unit

_REQUESTED = "requested-record"


@pytest.mark.parametrize(
    "family",
    ["share", "attachment", "reply", "forward", "delete_mail", "rsvp", "update", "delete", "draft"],
)
@pytest.mark.parametrize("returned", [_REQUESTED, "other-record", None])
async def test_record_identity_is_verified_before_capturing_a_confirmation(
    monkeypatch: pytest.MonkeyPatch, family: str, returned: str | None
) -> None:
    """The actual preview owner refuses mismatch before cards, writers or signatures."""
    identity = "mailbox_draft_id" if family == "draft" else "id"
    record: dict[str, object] = {
        "name": "Shown file",
        "summary": "Shown meeting",
        "subject": "Shown message",
        "from": "sender@example.org",
        "to": "recipient@example.org",
        "body": "Words",
        "mailbox_draft_revision": "revision",
        "attendees": [{"self": True, "responseStatus": "needsAction"}],
        "start": {"dateTime": "2027-01-04T09:00:00+01:00"},
        "end": {"dateTime": "2027-01-04T10:00:00+01:00"},
    }
    if returned is not None:
        record[identity] = returned
    provider = (
        ConnectorType.GOOGLE_CALENDAR
        if family in {"rsvp", "update", "delete"}
        else (
            ConnectorType.GOOGLE_DRIVE
            if family in {"share", "attachment"}
            else ConnectorType.GOOGLE_GMAIL
        )
    )
    client = source_client(
        provider,
        get_file_metadata=AsyncMock(return_value=record),
        get_message=AsyncMock(return_value=record),
        get_event=AsyncMock(return_value=record),
        get_draft=AsyncMock(return_value=record),
        get_own_address=AsyncMock(return_value="owner@example.org"),
    )
    writer = AsyncMock(return_value=("Words", None))
    signature = AsyncMock(return_value=None)
    monkeypatch.setattr("src.domains.agents.tools.emails_tools.reply_words", writer)
    monkeypatch.setattr(email_files, "read_signature", signature)
    monkeypatch.setattr(email_files, "open_active_client", opened_source(client))
    monkeypatch.setattr(
        "src.domains.agents.tools.calendar_tools.get_user_preferences",
        AsyncMock(return_value=("Europe/Paris", "en", None)),
    )
    arguments: dict[str, object] = {
        "file_id": _REQUESTED,
        "email": "recipient@example.org",
        "message_id": _REQUESTED,
        "event_id": _REQUESTED,
        "mailbox_draft_id": _REQUESTED,
        "calendar_id": "concrete@example.org",
        "timezone": "Europe/Paris",
        "response": "accepted",
        "body": "Words",
        "to": "recipient@example.org",
        "summary": "New title",
    }

    async def prepare() -> dict[str, object]:
        if family == "attachment":
            client.OUTGOING_FILE_MAX_BYTES = 1000
            files = await email_files.card_files(client, uuid4(), None, [_REQUESTED])
            return files[0]
        tools: dict[
            str,
            ShareFileTool
            | ReplyEmailDraftTool
            | ForwardEmailDraftTool
            | DeleteEmailDraftTool
            | RespondToEventTool
            | UpdateEventDraftTool
            | DeleteEventDraftTool
            | SendMailboxDraftTool,
        ] = {
            "share": ShareFileTool(),
            "reply": ReplyEmailDraftTool(),
            "forward": ForwardEmailDraftTool(),
            "delete_mail": DeleteEmailDraftTool(),
            "rsvp": RespondToEventTool(),
            "update": UpdateEventDraftTool(),
            "delete": DeleteEventDraftTool(),
            "draft": SendMailboxDraftTool(),
        }
        tool = tools[family]
        return await tool.execute_api_call(client, uuid4(), **arguments)

    if returned != _REQUESTED:
        with pytest.raises(ToolValidationError):
            await prepare()
        writer.assert_not_awaited()
        signature.assert_not_awaited()
    else:
        result = await prepare()
        source = SourceTarget.model_validate(result["source_target"])
        assert source.item_id == _REQUESTED


@pytest.mark.parametrize("provider", [ConnectorType.GOOGLE_DRIVE, ConnectorType.MICROSOFT_ONEDRIVE])
@pytest.mark.parametrize(
    ("requested", "returned", "refused"),
    [
        (_REQUESTED, _REQUESTED, False),
        (_REQUESTED, "other-record", True),
        (_REQUESTED, None, True),
        ("root", "concrete-root", False),
        ("root", "root", True),
        ("root", None, True),
    ],
)
async def test_drive_transport_preview_and_actual_share_use_one_concrete_id(
    monkeypatch: pytest.MonkeyPatch,
    provider: ConnectorType,
    requested: str,
    returned: str | None,
    refused: bool,
) -> None:
    """Real native readers preserve documented root aliases but never freeze an alias."""
    owner = uuid4()
    credentials = ConnectorCredentials(access_token="synthetic", account_binding="shown")
    client: GoogleDriveClient | MicrosoftOneDriveClient = (
        GoogleDriveClient(owner, credentials, DetachedConnectorService())
        if provider is ConnectorType.GOOGLE_DRIVE
        else MicrosoftOneDriveClient(owner, credentials, DetachedConnectorService())
    )
    raw: dict[str, object] = {"name": "Shown file"}
    if returned is not None:
        raw["id"] = returned
    monkeypatch.setattr(client, "_make_request", AsyncMock(return_value=raw))
    act = AsyncMock(return_value={"id": "permission"})
    monkeypatch.setattr(client, "share_with", act)
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(client, provider)),
    )
    try:
        tool = ShareFileTool()
        if refused:
            with pytest.raises(ToolValidationError):
                await tool.execute_api_call(
                    client, owner, file_id=requested, email="recipient@example.org"
                )
            act.assert_not_awaited()
        else:
            result = await tool.execute_api_call(
                client, owner, file_id=requested, email="recipient@example.org"
            )
            output = tool.format_registry_response(result)
            content = next(iter(output.registry_updates.values())).payload["content"]
            assert isinstance(content, dict) and content["file_id"] == returned
            source = SourceTarget.model_validate(content["source_target"])
            assert source.item_id == returned and source.item_id != "root"
            executed = await execute_file_share_draft(content, owner, object())
            assert executed["success"] is True
            act.assert_awaited_once_with(returned, "recipient@example.org", "reader", message=None)
    finally:
        await client.close()


@pytest.mark.parametrize("action", ["update", "delete"])
@pytest.mark.parametrize("stage", ["occurrence", "master"])
@pytest.mark.parametrize("returned", ["matching", "other-record", None])
async def test_confirmed_calendar_reread_proves_occurrence_and_master_identity(
    monkeypatch: pytest.MonkeyPatch, action: str, stage: str, returned: str | None
) -> None:
    """An unrelated safety read must not redirect a confirmed act to another series."""
    occurrence: dict[str, object] = {"id": _REQUESTED, "recurringEventId": "series"}
    master: dict[str, object] = {
        "id": "series",
        "start": {"dateTime": "2027-01-04T09:00:00+01:00"},
    }
    selected = occurrence if stage == "occurrence" else master
    if returned is None:
        selected.pop("id")
    elif returned != "matching":
        selected["id"] = returned
    act = AsyncMock(return_value={"id": "series"} if action == "update" else True)
    client = source_client(
        ConnectorType.GOOGLE_CALENDAR,
        get_event=AsyncMock(side_effect=[occurrence, master]),
        update_event=act,
        delete_event=act,
    )
    proof = capture_source_target(
        client,
        ConnectorType.GOOGLE_CALENDAR,
        item_id=_REQUESTED,
        container_id="concrete@example.org",
    )
    content = {
        "event_id": _REQUESTED,
        "calendar_id": "concrete@example.org",
        "source_target": proof.model_dump(mode="json"),
        "scope": "series",
        "summary": "Confirmed title",
        "timezone": "Europe/Paris",
    }
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(client, ConnectorType.GOOGLE_CALENDAR)),
    )
    execute = execute_event_update_draft if action == "update" else execute_event_delete_draft
    result = await execute(content, uuid4(), object())
    assert explicit_success(result) is (returned == "matching")
    if returned == "matching":
        act.assert_awaited_once()
        assert act.await_args is not None and act.await_args.kwargs["event_id"] == "series"
    else:
        act.assert_not_awaited()
        assert error_code_of(result) == "STALE_STATE"
    client.close.assert_awaited_once()


@pytest.mark.parametrize("returned", [_REQUESTED, "other-record", None])
async def test_confirmed_mailbox_reread_cannot_substitute_another_handle_with_identical_words(
    monkeypatch: pytest.MonkeyPatch, returned: str | None
) -> None:
    """Equal content and revision never replace the identity of the approved draft."""
    live: dict[str, object] = {
        "to": "recipient@example.org",
        "subject": "Words",
        "body": "Same words",
        "mailbox_draft_revision": "same-revision",
    }
    if returned is not None:
        live["mailbox_draft_id"] = returned
    act = AsyncMock(return_value={"id": "sent"})
    client = source_client(
        ConnectorType.GOOGLE_GMAIL,
        get_draft=AsyncMock(return_value=live),
        send_draft=act,
        update_draft=AsyncMock(),
    )
    proof = capture_source_target(client, ConnectorType.GOOGLE_GMAIL, item_id=_REQUESTED)
    content = {
        **live,
        "mailbox_draft_id": _REQUESTED,
        "source_target": proof.model_dump(mode="json"),
        FIELD_DIGEST: live_digest(live),
    }
    monkeypatch.setattr(
        "src.domains.agents.tools.mailbox_draft_send_tools.resolve_client_for_category",
        AsyncMock(return_value=(client, ConnectorType.GOOGLE_GMAIL)),
    )
    if returned == _REQUESTED:
        result = await execute_mailbox_draft_send_draft(content, uuid4(), object())
        assert explicit_success(result)
        act.assert_awaited_once_with(_REQUESTED)
    else:
        with pytest.raises(SourceTargetChangedError):
            await execute_mailbox_draft_send_draft(content, uuid4(), object())
        act.assert_not_awaited()
    client.update_draft.assert_not_awaited()
    client.close.assert_awaited_once()
