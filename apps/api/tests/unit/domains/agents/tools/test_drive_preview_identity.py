"""Drive previews certify the record actually returned and close confirmed clients."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.agents.draft_source import capture_source_target
from src.domains.agents.tools import drive_tools, workspace_docs_executors
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.agents.tools.workspace_docs_tools import (
    AppendDocumentTextTool,
    ReplaceDocumentTextTool,
)
from src.domains.connectors import provider_resolver
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService

pytestmark = pytest.mark.unit
type Drive = GoogleDriveClient | MicrosoftOneDriveClient
PROVIDERS = (ConnectorType.GOOGLE_DRIVE, ConnectorType.MICROSOFT_ONEDRIVE)


def _client(provider: ConnectorType) -> Drive:
    cls = GoogleDriveClient if provider is ConnectorType.GOOGLE_DRIVE else MicrosoftOneDriveClient
    return cls(
        uuid4(),
        ConnectorCredentials(access_token="unit-token", account_binding="source-account"),
        DetachedConnectorService(),
    )


def _metadata(identity: str | None) -> dict[str, object]:
    result: dict[str, object] = {
        "name": "Document.txt",
        "mimeType": "text/plain",
        "file": {"mimeType": "text/plain"},
        "size": 6,
        "headRevisionId": "revision-1",
        "eTag": "revision-1",
    }
    if identity is not None:
        result["id"] = identity
    return result


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize(
    "requested,returned",
    [("file", "file"), ("file", "another"), ("file", None), ("root", "concrete-root")],
)
async def test_deletion_preview_names_only_the_requested_or_resolved_record(
    monkeypatch: pytest.MonkeyPatch, provider: ConnectorType, requested: str, returned: str | None
) -> None:
    client = _client(provider)
    monkeypatch.setattr(client, "_make_request", AsyncMock(return_value=_metadata(returned)))
    try:
        tool = drive_tools.DeleteFileDraftTool()
        if requested != "root" and returned != requested:
            with pytest.raises(ToolValidationError):
                await tool.execute_api_call(client, client.user_id, file_id=requested)
        else:
            result = await tool.execute_api_call(client, client.user_id, file_id=requested)
            assert result["file_id"] == returned
            target = result["source_target"]
            assert isinstance(target, dict) and target["item_id"] == returned
    finally:
        await client.close()


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("outcome", ["success", "false", "timeout", "cancelled", "unproven"])
async def test_confirmed_deletion_closes_its_client_on_every_exit(
    monkeypatch: pytest.MonkeyPatch, provider: ConnectorType, outcome: str
) -> None:
    client = _client(provider)
    original_close = client.close
    close = AsyncMock(wraps=original_close)
    write = AsyncMock(return_value=outcome != "false")
    error = {"timeout": TimeoutError, "cancelled": asyncio.CancelledError}.get(outcome)
    if error is not None:
        write.side_effect = error()
    monkeypatch.setattr(client, "close", close)
    monkeypatch.setattr(client, "delete_file", write)
    monkeypatch.setattr(
        provider_resolver, "resolve_client_for_category", AsyncMock(return_value=(client, provider))
    )
    content: dict[str, object] = {"file_id": "file", "file": {"name": "Document.txt"}}
    if outcome != "unproven":
        content["source_target"] = capture_source_target(
            client, provider, item_id="file"
        ).model_dump(mode="json")
    try:
        if error is not None:
            with pytest.raises(error):
                await drive_tools.execute_file_delete_draft(content, client.user_id, None)
        else:
            result = await drive_tools.execute_file_delete_draft(content, client.user_id, None)
            assert result["success"] is (outcome == "success")
        close.assert_awaited_once()
        assert write.await_count == (0 if outcome == "unproven" else 1)
    finally:
        await original_close()


@pytest.mark.parametrize("kind", ["append", "replace"])
@pytest.mark.parametrize("returned", ["file", "another", None])
async def test_text_preview_and_write_refuse_mismatched_provider_metadata(
    monkeypatch: pytest.MonkeyPatch, kind: Literal["append", "replace"], returned: str | None
) -> None:
    client = _client(ConnectorType.GOOGLE_DRIVE)
    assert isinstance(client, GoogleDriveClient)
    monkeypatch.setattr(client, "_make_request", AsyncMock(return_value=_metadata(returned)))
    content_read = AsyncMock(return_value=b"Before")
    monkeypatch.setattr(client, "get_file_content", content_read)
    write = AsyncMock(return_value={"id": "file"})
    monkeypatch.setattr(client, "replace_content", write)

    @asynccontextmanager
    async def current_drive(*args: object) -> AsyncIterator[GoogleDriveClient]:
        yield client

    monkeypatch.setattr(workspace_docs_executors, "_confirmed_drive", current_drive)
    tool = AppendDocumentTextTool() if kind == "append" else ReplaceDocumentTextTool()
    executor = (
        workspace_docs_executors.execute_document_append_draft
        if kind == "append"
        else workspace_docs_executors.execute_document_replace_draft
    )
    try:
        prepared = await tool.execute_api_call(client, client.user_id, file_id="file", text="After")
        if returned != "file":
            assert prepared["success"] is False
            assert prepared["error"] == "file_changed_meanwhile"
            content_read.assert_not_awaited()
            write.assert_not_awaited()
        else:
            assert prepared["success"] is True
            result = await executor(prepared, client.user_id, object())
            assert result["success"] is True
            write.assert_awaited_once()
            assert write.await_args is not None and write.await_args.args[0] == "file"
    finally:
        await client.close()
