"""Workspace previews and confirmations remain bound to their actual source."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Literal
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.domains.agents.draft_source import (
    SourceTarget,
    SourceTargetChangedError,
    capture_source_target,
)
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.tools import workspace_docs_executors as executors
from src.domains.agents.tools import workspace_docs_tools as tools
from src.domains.connectors.clients.drive_text import DriveText
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService

pytestmark = pytest.mark.unit

Kind = Literal["sheet", "append", "replace"]
type WorkspaceTool = tools.WriteSpreadsheetTool | tools.AppendDocumentTextTool | tools.ReplaceDocumentTextTool

_TOOLS: dict[Kind, Callable[[], WorkspaceTool]] = {
    "sheet": tools.WriteSpreadsheetTool,
    "append": tools.AppendDocumentTextTool,
    "replace": tools.ReplaceDocumentTextTool,
}
_EXECUTORS = {
    "sheet": executors.execute_spreadsheet_write_draft,
    "append": executors.execute_document_append_draft,
    "replace": executors.execute_document_replace_draft,
}


@dataclass
class Content:
    """Transport substitute for the content, not the source-admission boundary."""

    sheet_id: str = "0"
    writes: list[tuple[object, ...]] = field(default_factory=list)
    reads: list[str] = field(default_factory=list)

    async def get_spreadsheet(self, file_id: str) -> dict[str, object]:
        self.reads.append(file_id)
        return {
            "properties": {"title": "Fixture"},
            "sheets": [{"properties": {"sheetId": 0, "title": "Tab"}}],
        }

    async def write_refusal(self, address: str, values: list[list[str]]) -> None:
        return None

    async def sheet_identity(self, file_id: str, sheet: str, *, metadata: object = None) -> str:
        self.reads.append(file_id)
        return self.sheet_id

    async def read_title(self, file_id: str) -> str:
        self.reads.append(file_id)
        return "Fixture"

    async def read_version(self, file_id: str) -> DriveText:
        self.reads.append(file_id)
        return DriveText("Fixture", "Before", "version-1")

    async def append_text(self, file_id: str, text: str) -> None:
        self.writes.append((file_id, text))

    async def replace_text(self, file_id: str, text: str, tag: str) -> None:
        self.writes.append((file_id, text, tag))

    async def append_rows(self, file_id: str, sheet: str, values: list[list[str]]) -> int:
        self.writes.append((file_id, sheet, values))
        return len(values)

    async def write_range(
        self, file_id: str, sheet: str, address: str, values: list[list[str]]
    ) -> int:
        self.writes.append((file_id, sheet, address, values))
        return sum(len(row) for row in values)


@pytest.fixture
def content(monkeypatch: pytest.MonkeyPatch) -> Content:
    value = Content()

    @asynccontextmanager
    async def opened(drive: object, user_id: UUID) -> AsyncIterator[Content]:
        yield value

    for owner in (tools, executors):
        monkeypatch.setattr(owner, "documents_of", opened)
        monkeypatch.setattr(owner, "spreadsheets_of", opened)
    return value


def _drive(account: str = "fixture-account") -> GoogleDriveClient:
    return GoogleDriveClient(
        uuid4(),
        ConnectorCredentials(access_token="synthetic", account_binding=account),
        DetachedConnectorService(),
    )


async def _preview(kind: Kind, drive: GoogleDriveClient) -> dict[str, object]:
    tool = _TOOLS[kind]()
    return await tool.execute_api_call(
        drive, drive.user_id, file_id="file-1", text="New", sheet_name="Tab", values=[["1"]]
    )


@pytest.mark.parametrize("kind", ["sheet", "append", "replace"])
async def test_real_preview_carries_account_file_and_sheet_source(
    kind: Kind, content: Content
) -> None:
    drive = _drive()
    try:
        result = await _preview(kind, drive)
        source = SourceTarget.model_validate(result.get("source_target"))
        assert source == capture_source_target(
            drive,
            ConnectorType.GOOGLE_DRIVE,
            item_id="file-1",
            container_id="0" if kind == "sheet" else None,
        )
        tool = _TOOLS[kind]()
        output = tool.format_registry_response(result)
        stored = next(iter(output.registry_updates.values())).payload["content"]
        assert SourceTarget.model_validate(stored["source_target"]) == source
        assert not content.writes
    finally:
        await drive.close()


@pytest.mark.parametrize("kind", ["sheet", "append", "replace"])
@pytest.mark.parametrize("changed", ["missing", "account", "provider", "file"])
async def test_confirmed_write_refuses_changed_source_before_content_access(
    monkeypatch: pytest.MonkeyPatch, kind: Kind, changed: str, content: Content
) -> None:
    drive = _drive()
    proof = capture_source_target(
        drive,
        ConnectorType.GOOGLE_DRIVE,
        item_id="file-1",
        container_id="0" if kind == "sheet" else None,
    ).model_dump(mode="json")
    content_data: dict[str, object] = {
        "file_id": "file-1",
        "sheet_name": "Tab",
        "mode": "append",
        "values": [["1"]],
        "text": "New",
        "tag": "version-1",
        "source_target": proof,
    }
    if changed == "missing":
        content_data.pop("source_target")
    elif changed == "file":
        content_data["file_id"] = "another-file"
    elif changed == "provider":
        proof["provider"] = ConnectorType.MICROSOFT_ONEDRIVE.value
    else:
        drive.credentials.account_binding = "another-account"
    monkeypatch.setitem(executors._DRIVES, ConnectorType.GOOGLE_DRIVE, lambda *args: drive)
    service = MagicMock()
    service.get_connector_credentials = AsyncMock(return_value=drive.credentials)
    deps = MagicMock(get_connector_service=AsyncMock(return_value=service))
    with pytest.raises(SourceTargetChangedError):
        await _EXECUTORS[kind](content_data, drive.user_id, deps)
    assert not content.writes
    assert not content.reads


@pytest.mark.parametrize(
    "model,draft_type,content_data",
    [
        (
            tools.SpreadsheetWriteDraftInput,
            DraftType.SPREADSHEET_WRITE,
            {"file_id": "file-1", "sheet_name": "Tab", "mode": "append", "values": [["1"]]},
        ),
        (
            tools.DocumentAppendDraftInput,
            DraftType.DOCUMENT_APPEND,
            {"file_id": "file-1", "text": "Append"},
        ),
        (
            tools.DocumentReplaceDraftInput,
            DraftType.DOCUMENT_REPLACE,
            {"file_id": "file-1", "text": "Replace", "tag": "version-1"},
        ),
    ],
)
def test_historical_workspace_drafts_remain_readable_without_source_proof(
    model: type[
        tools.SpreadsheetWriteDraftInput
        | tools.DocumentAppendDraftInput
        | tools.DocumentReplaceDraftInput
    ],
    draft_type: DraftType,
    content_data: dict[str, object],
) -> None:
    restored = model.model_validate(content_data)
    assert restored.source_target is None
    draft = Draft(type=draft_type, content=restored.model_dump())
    assert draft.get_summary("en")
    assert draft.get_detailed_preview("en", "UTC")


async def test_rebound_sheet_title_is_refused_before_writing(
    monkeypatch: pytest.MonkeyPatch, content: Content
) -> None:
    drive = _drive()
    proof = capture_source_target(
        drive, ConnectorType.GOOGLE_DRIVE, item_id="file-1", container_id="0"
    )
    content.sheet_id = "7"
    monkeypatch.setitem(executors._DRIVES, ConnectorType.GOOGLE_DRIVE, lambda *args: drive)
    service = MagicMock(get_connector_credentials=AsyncMock(return_value=drive.credentials))
    deps = MagicMock(get_connector_service=AsyncMock(return_value=service))
    with pytest.raises(SourceTargetChangedError):
        await executors.execute_spreadsheet_write_draft(
            {
                "file_id": "file-1",
                "sheet_name": "Tab",
                "values": [["1"]],
                "source_target": proof.model_dump(),
            },
            drive.user_id,
            deps,
        )
    assert not content.writes
