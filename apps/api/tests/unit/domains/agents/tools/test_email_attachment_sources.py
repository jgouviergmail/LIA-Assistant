"""Drive attachments are checked on the real download client before any bytes or mail leave."""

from asyncio import CancelledError
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.tools.email_draft_execution import execute_email_draft
from src.domains.agents.tools.emails_tools import SendEmailDraftTool
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.workbench.errors import PROVIDER_UNAVAILABLE
from src.domains.workbench.features import WorkbenchTool
from tests.helpers.draft_sources import assert_private_draft_sources

pytestmark = pytest.mark.unit


def _credentials(binding: str) -> ConnectorCredentials:
    return ConnectorCredentials(
        access_token="synthetic",
        refresh_token="unused",
        account_binding=binding,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


@asynccontextmanager
async def _transfer(owner: UUID) -> AsyncIterator[None]:
    yield


@pytest.mark.parametrize(
    "change",
    [
        None,
        "account",
        "provider",
        "new_file",
        "removed_file",
        "missing_proof",
        "cancelled",
        "read_failure",
    ],
)
async def test_drive_proof_reaches_download_and_blocks_the_wrong_attachment(
    change: str | None,
) -> None:
    user = uuid4()
    mail = GoogleGmailClient(user, _credentials("mail"), MagicMock())
    shown = GoogleDriveClient(user, _credentials("files-shown"), MagicMock())
    actual: GoogleDriveClient | MicrosoftOneDriveClient = (
        GoogleDriveClient(user, _credentials("files-other"), MagicMock())
        if change == "account"
        else shown
    )
    if change == "provider":
        actual = MicrosoftOneDriveClient(user, _credentials("files-shown"), MagicMock())

    async def preview_metadata(file_id: str, fields: list[str]) -> dict[str, object]:
        return {"id": file_id, "name": "Synthetic", "mimeType": "text/plain", "size": "4"}

    preview_reads = AsyncMock(side_effect=preview_metadata)
    reads = AsyncMock(return_value={"name": "Synthetic", "mimeType": "text/plain", "size": "4"})
    bytes_read = AsyncMock(return_value=b"data")
    if change in ("cancelled", "read_failure"):
        bytes_read.side_effect = CancelledError if change == "cancelled" else OSError
    sent = AsyncMock(return_value={"id": "sent"})
    closed: list[str] = []

    @asynccontextmanager
    async def preview(category: str, owner: UUID) -> AsyncIterator[ActiveClient]:
        assert category == "files" and owner == user
        yield ActiveClient(shown, shown.connector_type, None)
        closed.append("preview")

    @asynccontextmanager
    async def download(tool: WorkbenchTool, owner: UUID) -> AsyncIterator[ActiveClient]:
        assert tool is WorkbenchTool.FILES and owner == user
        try:
            yield ActiveClient(actual, actual.connector_type, None)
        finally:
            closed.append("download")

    with (
        patch("src.domains.agents.tools.email_files.open_active_client", preview),
        patch("src.domains.agents.tools.email_files.read_signature", AsyncMock(return_value=None)),
        patch.object(shown, "get_file_metadata", preview_reads),
    ):
        tool = SendEmailDraftTool()
        raw = await tool.execute_api_call(
            mail,
            user,
            to="recipient@example.test",
            subject="Synthetic",
            body="Words",
            drive_file_ids=["first", "second"],
        )
        output = tool.format_registry_response(raw)
    content = next(iter(output.registry_updates.values())).payload["content"]
    assert_private_draft_sources(output)
    assert isinstance(content, dict)
    sources = content.get("source_dependencies")
    assert isinstance(sources, list) and len(sources) == 2
    assert "source_binding" not in output.message
    if change == "new_file":
        content["files"][1]["id"] = "unpreviewed"
    elif change == "removed_file":
        content["files"] = content["files"][1:]
    elif change == "missing_proof":
        content.pop("source_dependencies")
    with (
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(mail, mail.connector_type)),
        ),
        patch("src.domains.workbench.files_service.open_tool_client", download),
        patch("src.domains.workbench.files_service.one_transfer", _transfer),
        patch.object(actual, "get_file_metadata", reads),
        patch.object(actual, "get_file_content", bytes_read),
        patch.object(mail, "send_email", sent),
    ):
        if change in (None, "removed_file"):
            result = await execute_email_draft(content, user, object())
            assert result["success"] is True
            sent.assert_awaited_once()
            assert sent.await_args is not None
            files = sent.await_args.kwargs["attachments"]
            assert len(files) == (1 if change == "removed_file" else 2)
            assert all(file.data == b"data" for file in files)
            assert bytes_read.await_count == len(files)
        elif change in ("cancelled", "read_failure"):
            with pytest.raises(
                CancelledError if change == "cancelled" else BaseAPIException
            ) as refused:
                await execute_email_draft(content, user, object())
            if change == "read_failure":
                assert isinstance(refused.value, BaseAPIException)
                detail: object = refused.value.detail
                assert isinstance(detail, dict) and detail == {"code": PROVIDER_UNAVAILABLE}
            sent.assert_not_awaited()
            bytes_read.assert_awaited_once()
        else:
            with pytest.raises(SourceTargetChangedError):
                await execute_email_draft(content, user, object())
            sent.assert_not_awaited()
            # An unpreviewed second file may follow the first read, but none of its bytes leave.
            assert reads.await_count == (1 if change == "new_file" else 0)
            assert bytes_read.await_count == reads.await_count
    assert closed[0] == "preview" and closed[-1] == "download"
