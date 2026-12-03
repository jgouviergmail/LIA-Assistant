"""Sharing a file and sending a mailbox draft retain the exact preview source."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.tools.file_share_tools import ShareFileTool, execute_file_share_draft
from src.domains.agents.tools.mailbox_draft_send_tools import (
    SendMailboxDraftTool,
    execute_mailbox_draft_send_draft,
)
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("kind", ["file_share", "mailbox_draft_send"])
@pytest.mark.parametrize("change", [None, "missing", "account", "item"])
async def test_record_source_is_verified_before_sharing_or_sending(
    kind: str, change: str | None
) -> None:
    user = uuid4()
    credentials = ConnectorCredentials(
        access_token="synthetic",
        refresh_token="unused",
        account_binding="shown",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    client = (GoogleDriveClient if kind == "file_share" else GoogleGmailClient)(
        user, credentials, MagicMock()
    )
    live = {
        "mailbox_draft_id": "shown",
        "mailbox_draft_revision": "rev1",
        "to": "recipient@example.org",
        "subject": "Synthetic",
        "body": "Words",
    }
    read = AsyncMock(
        return_value={"id": "shown", "name": "Synthetic"} if kind == "file_share" else live
    )
    with patch.object(client, "get_file_metadata" if kind == "file_share" else "get_draft", read):
        if isinstance(client, GoogleDriveClient):
            file_tool = ShareFileTool()
            raw = await file_tool.execute_api_call(
                client, user, file_id="shown", email="recipient@example.org", role="reader"
            )
            output = file_tool.format_registry_response(raw)
        else:
            mail_tool = SendMailboxDraftTool()
            raw = await mail_tool.execute_api_call(client, user, mailbox_draft_id="shown")
            output = mail_tool.format_registry_response(raw)
    content = next(iter(output.registry_updates.values())).payload["content"]
    assert isinstance(content, dict) and isinstance(content.get("source_target"), dict)
    if change == "missing":
        content.pop("source_target")
    elif change == "account":
        client.credentials.account_binding = "other"
    elif change == "item":
        content["file_id" if kind == "file_share" else "mailbox_draft_id"] = "other"
    act = AsyncMock(return_value={"id": "done"})
    reread = AsyncMock(return_value=live)
    close = AsyncMock(wraps=client.close)
    resolver = (
        "src.domains.connectors.provider_resolver.resolve_client_for_category"
        if kind == "file_share"
        else "src.domains.agents.tools.mailbox_draft_send_tools.resolve_client_for_category"
    )
    with (
        patch(resolver, AsyncMock(return_value=(client, client.connector_type))),
        patch.object(client, "share_with" if kind == "file_share" else "send_draft", act),
        patch.object(client, "get_draft", reread, create=True),
        patch.object(client, "close", close),
    ):
        execute = (
            execute_file_share_draft if kind == "file_share" else execute_mailbox_draft_send_draft
        )
        if change is None:
            result = await execute(content, user, object())
            assert result["success"] is True
            act.assert_awaited_once()
        else:
            with pytest.raises(SourceTargetChangedError):
                await execute(content, user, object())
            act.assert_not_awaited()
            reread.assert_not_awaited()
    close.assert_awaited_once()
