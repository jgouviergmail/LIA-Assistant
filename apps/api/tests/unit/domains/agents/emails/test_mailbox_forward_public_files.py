"""Files named at the public forward tool survive validation and reach the mailbox."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from langchain_core.tools import BaseTool

from src.domains.agents.tools import email_files, mailbox_drafts_tools
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from src.domains.llm_config.jev_settings import JevSnapshot
from src.infrastructure.email.outgoing import OutgoingAttachment
from tests.helpers.native_draft_sources import source_fields
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "provider",
    [ConnectorType.GOOGLE_GMAIL, ConnectorType.MICROSOFT_OUTLOOK, ConnectorType.APPLE_EMAIL],
)
async def test_forward_keeps_named_and_drive_files_at_the_public_door(
    provider: ConnectorType, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, held_id = uuid4(), uuid4()
    credentials = ConnectorCredentials(access_token="unused", account_binding="synthetic")
    client = MagicMock(
        connector_type=provider,
        credentials=credentials,
        OUTGOING_FILE_MAX_BYTES=1000,
        create_forward_draft=AsyncMock(
            return_value={"id": "draft-message", "mailbox_draft_id": "saved", "body": "note"}
        ),
    )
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
        "src.domains.connectors.provider_resolver.resolve_active_connector",
        AsyncMock(return_value=provider),
    )
    monkeypatch.setattr(
        mailbox_drafts_tools, "get_user_preferences", AsyncMock(return_value=("UTC", "en", "en_US"))
    )
    monkeypatch.setattr(email_files, "read_signature", AsyncMock(return_value=None))
    monkeypatch.setattr(
        "src.domains.agents.services.qualification.service.load_jev_snapshot",
        AsyncMock(return_value=JevSnapshot(requested=False, readiness="ready")),
    )
    held = AsyncMock(return_value=[{"id": str(held_id), "origin": "held", "size": 1}])
    drive_client = GoogleDriveClient(owner, credentials, DetachedConnectorService())
    drive = AsyncMock(
        return_value=[
            {
                **source_fields(drive_client, ConnectorType.GOOGLE_DRIVE, item_id="drive-file"),
                "id": "drive-file",
                "origin": "drive",
                "size": 1,
            }
        ]
    )
    carried = AsyncMock(
        return_value=(
            OutgoingAttachment("held.txt", "text/plain", b"a"),
            OutgoingAttachment("drive.txt", "text/plain", b"b"),
        )
    )
    monkeypatch.setattr(email_files, "_held", held)
    monkeypatch.setattr(email_files, "_on_drive", drive)
    monkeypatch.setattr(email_files, "carried_files", carried)
    runtime = make_tool_runtime(
        user_id=owner,
        state={},
        store=MagicMock(aget=AsyncMock(return_value=None), aput=AsyncMock()),
    )

    assert isinstance(mailbox_drafts_tools.create_mailbox_forward_draft_tool, BaseTool)
    result = await mailbox_drafts_tools.create_mailbox_forward_draft_tool.ainvoke(
        {
            "message_id": "received",
            "to": "person@example.org",
            "body": "note",
            "file_names": ["held.txt"],
            "drive_file_ids": ["drive-file"],
            "runtime": runtime,
        }
    )

    assert isinstance(result, UnifiedToolOutput) and result.success
    held.assert_awaited_once_with(owner, ["held.txt"])
    drive.assert_awaited_once_with(owner, ["drive-file"])
    check = carried.await_args.kwargs["source_check"]
    assert callable(check)
    check(drive_client, ConnectorType.GOOGLE_DRIVE, "drive-file")
    carried.assert_awaited_once_with(
        owner, [held_id], ["drive-file"], max_bytes=1000, source_check=check
    )
    client.create_forward_draft.assert_awaited_once_with(
        "received", "person@example.org", body="note", cc=None, attachments=carried.return_value
    )
