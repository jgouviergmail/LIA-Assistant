"""Google Sheets API client (lot F, 2026-08).

Rides the existing GOOGLE_DRIVE OAuth token: the Sheets API accepts the
already-granted ``auth/drive`` scope, so no new scope and no re-consent.
Reads plus range update / row append — writes are only reachable through
the HITL draft flow (workspace_docs_tools).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import structlog

from src.core.constants import SHEETS_READ_MAX_COLUMN
from src.domains.connectors.clients.base_google_client import BaseGoogleClient
from src.domains.connectors.clients.office_files import OfficeContentRefusedError, OfficeRefusal
from src.domains.connectors.models import ConnectorType

logger = structlog.get_logger(__name__)


def _quoted_sheet(title: str) -> str:
    """A sheet's name in A1 notation: a quote inside it is doubled, or the API answers 400."""
    return "'" + title.replace("'", "''") + "'"


def _native_sheet_id(metadata: Mapping[str, object], title: str) -> str:
    """Require one exact title and its native integer identity, including zero."""
    sheets = metadata.get("sheets")
    if not isinstance(sheets, list):
        raise OfficeContentRefusedError(OfficeRefusal.CHANGED)
    matches: list[Mapping[str, object]] = []
    for sheet in sheets:
        properties = sheet.get("properties") if isinstance(sheet, Mapping) else None
        if isinstance(properties, Mapping) and properties.get("title") == title:
            matches.append(properties)
    if len(matches) != 1:
        raise OfficeContentRefusedError(OfficeRefusal.CHANGED)
    identity = matches[0].get("sheetId")
    if type(identity) is not int or identity < 0:
        raise OfficeContentRefusedError(OfficeRefusal.CHANGED)
    return str(identity)


class GoogleSheetsClient(BaseGoogleClient):
    """Read access to Google Sheets content (Drive-token ride-along)."""

    connector_type = ConnectorType.GOOGLE_DRIVE
    api_base_url = "https://sheets.googleapis.com/v4"

    async def get_spreadsheet(self, spreadsheet_id: str) -> dict[str, Any]:
        """Spreadsheet metadata: title, stable sheet IDs, titles and exact grid sizes.

        Args:
            spreadsheet_id: Drive file id of the spreadsheet.

        Returns:
            {"properties": {"title"}, "sheets": [{"properties": {"sheetId", "title",
            "gridProperties": {"rowCount", "columnCount"}}}]}.
        """
        return await self._make_request(
            "GET",
            f"/spreadsheets/{spreadsheet_id}",
            params={
                "fields": (
                    "properties(title),"
                    "sheets(properties(sheetId,title,gridProperties(rowCount,columnCount)))"
                )
            },
        )

    async def sheet_identity(
        self, spreadsheet_id: str, sheet: str, *, metadata: Mapping[str, object] | None = None
    ) -> str:
        """Read the title's stable tab ID, reusing metadata only within its preview.

        Confirmation calls without metadata and therefore revalidates the mapping.
        This read is not an atomic precondition on a later values.append request.

        Args:
            spreadsheet_id: The drive file ID of the spreadsheet.
            sheet: Its exact tab title.
            metadata: The same preview's metadata, or None to read the provider now.

        Returns:
            The native sheet ID encoded as text, including zero.

        Raises:
            OfficeContentRefusedError: No unique tab with a valid native ID is found.
        """
        current = await self.get_spreadsheet(spreadsheet_id) if metadata is None else metadata
        return _native_sheet_id(current, sheet)

    async def get_values(self, spreadsheet_id: str, a1_range: str) -> dict[str, Any]:
        """Cell values for one A1 range.

        Args:
            spreadsheet_id: Drive file id of the spreadsheet.
            a1_range: A1 notation range (e.g. "'Feuille 1'!A1:ZZ50").

        Returns:
            {"values": [[...], ...]} (absent rows/cells omitted by the API).
        """
        encoded_range = quote(a1_range, safe="")
        response = await self._make_request(
            "GET", f"/spreadsheets/{spreadsheet_id}/values/{encoded_range}"
        )
        logger.info(
            "sheets_values_read",
            user_id=str(self.user_id),
            rows=len(response.get("values", [])),
        )
        return response

    async def read_rows(self, spreadsheet_id: str, sheet: str, max_rows: int) -> list[list[Any]]:
        """The first rows of a sheet.

        Args:
            spreadsheet_id: Drive file id of the spreadsheet.
            sheet: The sheet's exact title.
            max_rows: The most rows read.

        Returns:
            The rows, as the API gives them.
        """
        a1_range = f"{_quoted_sheet(sheet)}!A1:{SHEETS_READ_MAX_COLUMN}{max_rows}"
        return (await self.get_values(spreadsheet_id, a1_range)).get("values", [])

    async def write_refusal(self, a1_range: str, values: list[list[str]]) -> OfficeRefusal | None:
        """Nothing is refused ahead: the API judges the write itself."""
        return None

    async def write_range(
        self, spreadsheet_id: str, sheet: str, a1_range: str, values: list[list[str]]
    ) -> int:
        """Overwrite cells of a sheet (write — always behind HITL).

        Args:
            spreadsheet_id: Drive file id of the spreadsheet.
            sheet: The sheet's exact title.
            a1_range: The cells, without the sheet.
            values: Row-major cell values.

        Returns:
            The cells the API says it wrote.
        """
        target = f"{_quoted_sheet(sheet)}!{a1_range}"
        return int(
            (await self.update_values(spreadsheet_id, target, values)).get("updatedCells", 0)
        )

    async def append_rows(self, spreadsheet_id: str, sheet: str, values: list[list[str]]) -> int:
        """Add rows below a sheet's table (write — always behind HITL).

        Args:
            spreadsheet_id: Drive file id of the spreadsheet.
            sheet: The sheet's exact title.
            values: The rows.

        Returns:
            The rows the API says it wrote.
        """
        response = await self.append_values(spreadsheet_id, f"{_quoted_sheet(sheet)}!A1", values)
        return int((response.get("updates") or {}).get("updatedRows", 0))

    async def update_values(
        self, spreadsheet_id: str, a1_range: str, values: list[list[str]]
    ) -> dict[str, Any]:
        """Overwrite the cells of one A1 range (write — always behind HITL).

        USER_ENTERED input: formulas, numbers and dates behave as if the user
        typed them (raw mode would store "=SUM(...)" as literal text).

        Args:
            spreadsheet_id: Drive file id of the spreadsheet.
            a1_range: A1 notation range to overwrite.
            values: Row-major cell values.

        Returns:
            The API update summary (updatedCells, updatedRange, ...).
        """
        encoded_range = quote(a1_range, safe="")
        response = await self._make_request(
            "PUT",
            f"/spreadsheets/{spreadsheet_id}/values/{encoded_range}",
            params={"valueInputOption": "USER_ENTERED"},
            json_data={"values": values},
        )
        logger.info(
            "sheets_values_updated",
            user_id=str(self.user_id),
            updated_cells=response.get("updatedCells", 0),
        )
        return response

    async def append_values(
        self, spreadsheet_id: str, a1_range: str, values: list[list[str]]
    ) -> dict[str, Any]:
        """Append rows after the last data row of a table (write — behind HITL).

        Google locates the table containing ``a1_range`` and appends below it —
        no manual "find the first empty row" arithmetic.

        Args:
            spreadsheet_id: Drive file id of the spreadsheet.
            a1_range: A1 range identifying the target table (e.g. "'Feuil1'!A1").
            values: Rows to append (row-major).

        Returns:
            The API append summary ({"updates": {...}}).
        """
        encoded_range = quote(a1_range, safe="")
        response = await self._make_request(
            "POST",
            f"/spreadsheets/{spreadsheet_id}/values/{encoded_range}:append",
            params={"valueInputOption": "USER_ENTERED"},
            json_data={"values": values},
        )
        logger.info(
            "sheets_values_appended",
            user_id=str(self.user_id),
            updated_rows=(response.get("updates") or {}).get("updatedRows", 0),
        )
        return response
