"""Native worksheet identities survive title reuse and malformed metadata refuses."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.connectors.clients.google_sheets_client import GoogleSheetsClient
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.connectors.clients.office_files import OfficeContentRefusedError
from src.domains.connectors.clients.onedrive_office import OneDriveSpreadsheets
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService

pytestmark = pytest.mark.unit


def _credentials() -> ConnectorCredentials:
    return ConnectorCredentials(access_token="synthetic", account_binding="fixture")


async def test_google_metadata_requests_native_sheet_id(monkeypatch: pytest.MonkeyPatch) -> None:
    client = GoogleSheetsClient(uuid4(), _credentials(), DetachedConnectorService())
    request = AsyncMock(return_value={"sheets": []})
    monkeypatch.setattr(client, "_make_request", request)
    try:
        await client.get_spreadsheet("book")
        assert "sheetId" in request.call_args.kwargs["params"]["fields"]
    finally:
        await client.close()


@pytest.mark.parametrize("sheet_id", [0, 7])
async def test_google_preview_uses_the_metadata_already_read(
    monkeypatch: pytest.MonkeyPatch, sheet_id: int
) -> None:
    client = GoogleSheetsClient(uuid4(), _credentials(), DetachedConnectorService())
    request = AsyncMock(side_effect=AssertionError("Preview metadata must not be fetched twice"))
    monkeypatch.setattr(client, "_make_request", request)
    try:
        metadata = {"sheets": [{"properties": {"title": "Tab", "sheetId": sheet_id}}]}
        assert await client.sheet_identity("book", "Tab", metadata=metadata) == str(sheet_id)
        request.assert_not_awaited()
    finally:
        await client.close()


@pytest.mark.parametrize(
    "properties",
    [
        {"title": "Tab", "sheetId": True},
        {"title": "Tab", "sheetId": "0"},
        {"title": "Tab", "sheetId": -1},
        {"title": "Renamed", "sheetId": 0},
        {"title": "Tab"},
    ],
)
async def test_google_confirmation_refuses_an_unproven_or_renamed_tab(
    monkeypatch: pytest.MonkeyPatch, properties: dict[str, object]
) -> None:
    client = GoogleSheetsClient(uuid4(), _credentials(), DetachedConnectorService())
    request = AsyncMock(return_value={"sheets": [{"properties": properties}]})
    monkeypatch.setattr(client, "_make_request", request)
    try:
        with pytest.raises(OfficeContentRefusedError):
            await client.sheet_identity("book", "Tab")
        request.assert_awaited_once()
    finally:
        await client.close()


@pytest.mark.parametrize(
    "answer",
    [
        {"name": "Tab", "id": "{stable-id}"},
        {"name": "Tab", "id": ""},
        {"name": "Renamed", "id": "{stable-id}"},
        {"name": "Tab", "id": 1},
    ],
)
async def test_graph_identity_comes_from_the_workbook_api_not_its_downloaded_names(
    monkeypatch: pytest.MonkeyPatch, answer: dict[str, object]
) -> None:
    drive = MicrosoftOneDriveClient(uuid4(), _credentials(), DetachedConnectorService())
    request = AsyncMock(return_value=answer)
    monkeypatch.setattr(drive, "workbook_request", request)
    workbook = OneDriveSpreadsheets(drive)
    try:
        if answer == {"name": "Tab", "id": "{stable-id}"}:
            assert await workbook.sheet_identity("book", "Tab") == "{stable-id}"
        else:
            with pytest.raises(OfficeContentRefusedError):
                await workbook.sheet_identity("book", "Tab")
        assert request.call_args.args == ("GET", "book", "worksheets/Tab")
        assert request.call_args.kwargs["params"] == {"$select": "id,name"}
    finally:
        await drive.close()
