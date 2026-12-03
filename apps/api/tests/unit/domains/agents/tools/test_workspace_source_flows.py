"""Actual Workspace adapters carry preview identity through confirmed native writes."""

import asyncio
from collections.abc import AsyncIterator
from io import BytesIO
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from openpyxl import Workbook

from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.draft_source import SourceTarget, SourceTargetChangedError
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.tools import workspace_docs_executors as executors
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.workspace_docs_tools import (
    AppendDocumentTextTool,
    ReplaceDocumentTextTool,
    WriteSpreadsheetTool,
)
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.clients.google_sheets_client import GoogleSheetsClient
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.connectors.clients.office_files import OfficeRefusal
from src.domains.connectors.clients.onedrive_office import OneDriveSpreadsheets
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService

pytestmark = pytest.mark.unit

type Drive = GoogleDriveClient | MicrosoftOneDriveClient


@pytest.fixture
async def drive(provider: str) -> AsyncIterator[Drive]:
    credentials = ConnectorCredentials(access_token="synthetic", account_binding="fixture")
    client = (
        GoogleDriveClient(uuid4(), credentials, DetachedConnectorService())
        if provider == "google"
        else MicrosoftOneDriveClient(uuid4(), credentials, DetachedConnectorService())
    )
    try:
        yield client
    finally:
        await client.close()


@pytest.mark.parametrize("provider", ["graph"])
@pytest.mark.parametrize("mode", ["append", "update"])
async def test_personal_onedrive_keeps_byte_reads_and_refuses_writes_before_workbook_api(
    monkeypatch: pytest.MonkeyPatch, provider: str, mode: str, drive: Drive
) -> None:
    assert isinstance(drive, MicrosoftOneDriveClient)
    wire = WorksheetWire()
    _install_wire(monkeypatch, drive, wire)
    monkeypatch.setattr(drive, "drive_type", AsyncMock(return_value="personal"))
    request = AsyncMock(side_effect=AssertionError("A personal drive has no workbook API"))
    monkeypatch.setattr(drive, "workbook_request", request)
    sheets = OneDriveSpreadsheets(drive)
    assert await sheets.read_rows("book", "Tab", 10) == [["Existing", "Row"]]
    prepared = await WriteSpreadsheetTool().execute_api_call(
        drive,
        drive.user_id,
        file_id="book",
        sheet_name="Tab",
        values=[["New"]],
        mode=mode,
        a1_range="A1" if mode == "update" else "",
    )
    assert prepared["success"] is False
    assert prepared["error"] == OfficeRefusal.WRITES_NOT_HELD.value
    request.assert_not_awaited()


def _workbook() -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Tab"
    sheet.append(["Existing", "Row"])
    result = BytesIO()
    book.save(result)
    book.close()
    return result.getvalue()


@pytest.mark.parametrize("provider", ["google", "graph"])
@pytest.mark.parametrize("change", ["none", "rebind", "rename", "cancel"])
@pytest.mark.parametrize("mode", ["append", "update"])
async def test_real_spreadsheet_preview_and_confirmation_revalidate_the_native_tab(
    monkeypatch: pytest.MonkeyPatch, provider: str, change: str, mode: str, drive: Drive
) -> None:
    wire = WorksheetWire()
    _install_wire(monkeypatch, drive, wire)
    close = AsyncMock(wraps=drive.close)
    monkeypatch.setattr(drive, "close", close)
    monkeypatch.setitem(executors._DRIVES, drive.connector_type, lambda *args: drive)
    service = MagicMock(
        get_connector_credentials=AsyncMock(
            side_effect=lambda _user, kind: (
                drive.credentials if kind is drive.connector_type else None
            )
        )
    )
    deps = MagicMock(get_connector_service=AsyncMock(return_value=service))
    tool = WriteSpreadsheetTool()
    prepared = await tool.execute_api_call(
        drive,
        drive.user_id,
        file_id="book",
        sheet_name="Tab",
        values=[["=1+1", "2"]],
        mode=mode,
        a1_range="A1:B1" if mode == "update" else "",
    )
    output = tool.format_registry_response(prepared)
    resumed = _resumed_draft(output)
    proof = SourceTarget.model_validate(resumed.content["source_target"])
    assert proof.provider is drive.connector_type
    assert proof.container_id == ("0" if provider == "google" else "native-0")
    assert not wire.writes
    wire.change = change
    await _confirm(resumed, drive, deps, wire)
    close.assert_awaited_once()


def _resumed_draft(output: UnifiedToolOutput) -> Draft:
    item = next(iter(output.registry_updates.values()))
    restored = RegistryItem.model_validate_json(item.model_dump_json())
    draft = Draft(
        type=DraftType(restored.payload["draft_type"]), content=restored.payload["content"]
    )
    assert "source_target" not in restored.payload["detailed_preview"]
    assert "source_binding" not in output.message
    return Draft.model_validate_json(draft.model_dump_json())


@pytest.mark.parametrize("provider", ["google", "graph"])
@pytest.mark.parametrize("kind", ["append", "replace"])
@pytest.mark.parametrize("change", ["none", "cancel", "revision"])
async def test_real_text_file_preview_and_confirmation_preserve_the_revision_contract(
    monkeypatch: pytest.MonkeyPatch, provider: str, kind: str, change: str, drive: Drive
) -> None:
    metadata: dict[str, object] = {
        "id": "file",
        "name": "Fixture.txt",
        "mimeType": "text/plain",
        "size": 6,
        "eTag": "revision-1",
        "headRevisionId": "revision-1",
    }
    monkeypatch.setattr(drive, "get_file_metadata", AsyncMock(return_value=metadata))
    monkeypatch.setattr(drive, "get_file_content", AsyncMock(return_value=b"Before"))
    write = AsyncMock(return_value={"id": "file"})
    monkeypatch.setattr(drive, "replace_content", write)
    close = AsyncMock(wraps=drive.close)
    monkeypatch.setattr(drive, "close", close)
    monkeypatch.setitem(executors._DRIVES, drive.connector_type, lambda *args: drive)
    service = MagicMock(
        get_connector_credentials=AsyncMock(
            side_effect=lambda _user, candidate: (
                drive.credentials if candidate is drive.connector_type else None
            )
        )
    )
    deps = MagicMock(get_connector_service=AsyncMock(return_value=service))
    tool = AppendDocumentTextTool() if kind == "append" else ReplaceDocumentTextTool()
    prepared = await tool.execute_api_call(drive, drive.user_id, file_id="file", text="After")
    resumed = _resumed_draft(tool.format_registry_response(prepared))
    assert (
        SourceTarget.model_validate(resumed.content["source_target"]).provider
        is drive.connector_type
    )
    write.assert_not_awaited()
    if change == "revision":
        metadata.update(eTag="revision-2", headRevisionId="revision-2")
    if change == "cancel":
        write.side_effect = asyncio.CancelledError
    await _confirm_document(resumed, drive, deps, kind, change, write)
    close.assert_awaited_once()


async def _confirm_document(
    draft: Draft, drive: Drive, deps: object, kind: str, change: str, write: AsyncMock
) -> None:
    execute = (
        executors.execute_document_append_draft
        if kind == "append"
        else executors.execute_document_replace_draft
    )
    if change == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await execute(draft.content, drive.user_id, deps)
    else:
        result = await execute(draft.content, drive.user_id, deps)
        if change == "revision" and kind == "replace":
            assert result["error_code"] == "FILE_CHANGED"
            write.assert_not_awaited()
            return
        assert result["success"] is True
        expected = b"Before\nAfter\n" if kind == "append" else b"After"
        tag = "revision-2" if change == "revision" else "revision-1"
        write.assert_awaited_once_with("file", expected, "text/plain", tag)


class WorksheetWire:
    """Hermetic provider transport retaining its current tab identity and write bodies."""

    def __init__(self) -> None:
        self.change = "none"
        self.writes: list[tuple[str, object]] = []

    async def google(self, method: str, endpoint: str, **kwargs: object) -> dict[str, object]:
        if method == "GET":
            return {
                "properties": {"title": "Book"},
                "sheets": [
                    {
                        "properties": {
                            "title": "Renamed" if self.change == "rename" else "Tab",
                            "sheetId": 7 if self.change == "rebind" else 0,
                        }
                    }
                ],
            }
        self._write(endpoint, kwargs.get("json_data"))
        assert kwargs["params"] == {"valueInputOption": "USER_ENTERED"}
        if method == "POST":
            assert endpoint.endswith("/values/%27Tab%27%21A1:append")
            return {"updates": {"updatedRows": 1}}
        assert method == "PUT"
        assert endpoint.endswith("/values/%27Tab%27%21A1%3AB1")
        return {"updatedCells": 2}

    async def graph(
        self, method: str, file_id: str, endpoint: str, **kwargs: object
    ) -> dict[str, object]:
        assert file_id == "book"
        if method == "PATCH":
            self._write(endpoint, kwargs.get("json_data"))
            return {"rowCount": 1}
        if "/usedRange" in endpoint:
            return {"rowIndex": 0, "rowCount": 1, "columnIndex": 0, "cellCount": 2}
        return {
            "id": "native-7" if self.change == "rebind" else "native-0",
            "name": "Renamed" if self.change == "rename" else "Tab",
        }

    def _write(self, endpoint: str, body: object) -> None:
        if self.change == "cancel":
            raise asyncio.CancelledError
        self.writes.append((endpoint, body))


def _install_wire(
    monkeypatch: pytest.MonkeyPatch,
    drive: GoogleDriveClient | MicrosoftOneDriveClient,
    wire: WorksheetWire,
) -> None:
    async def google_request(
        client: GoogleSheetsClient, method: str, endpoint: str, **kwargs: object
    ) -> dict[str, object]:
        return await wire.google(method, endpoint, **kwargs)

    monkeypatch.setattr(GoogleSheetsClient, "_make_request", google_request)
    if isinstance(drive, MicrosoftOneDriveClient):
        monkeypatch.setattr(drive, "drive_type", AsyncMock(return_value="business"))
        monkeypatch.setattr(
            drive, "get_file_metadata", AsyncMock(return_value={"name": "Book.xlsx", "size": 100})
        )
        monkeypatch.setattr(drive, "get_file_content", AsyncMock(return_value=_workbook()))
        monkeypatch.setattr(drive, "workbook_request", wire.graph)


async def _confirm(
    draft: Draft,
    drive: GoogleDriveClient | MicrosoftOneDriveClient,
    deps: object,
    wire: WorksheetWire,
) -> None:
    if wire.change == "rebind":
        with pytest.raises(SourceTargetChangedError):
            await executors.execute_spreadsheet_write_draft(draft.content, drive.user_id, deps)
    elif wire.change == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await executors.execute_spreadsheet_write_draft(draft.content, drive.user_id, deps)
    else:
        result = await executors.execute_spreadsheet_write_draft(draft.content, drive.user_id, deps)
        assert result["success"] is (wire.change == "none")
        if wire.change == "rename":
            assert result["error_code"] == "FILE_CHANGED"
    assert bool(wire.writes) is (wire.change == "none")
