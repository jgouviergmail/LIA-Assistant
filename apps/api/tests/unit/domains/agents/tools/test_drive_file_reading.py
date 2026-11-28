"""A drive's file read through the reading door, and what a listing previews of it (2026-11-26).

What is pinned: the door reads what it knows by the declared type or, failing it, the name; a file
past the bound is refused before a byte moves; a corrupt file is a refusal by its code; and a
listing's preview states its cut instead of stopping at 10 000 characters in silence.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.core.constants import DRIVE_FILE_PREVIEW_MAX_CHARS, OFFICE_FILE_MAX_BYTES
from src.domains.agents.constants import FILE_CONTENT_TYPE_BINARY
from src.domains.agents.tools.drive_file_reading import (
    door_type_of,
    preview_fields,
    read_drive_file,
    turn_billing,
)
from src.domains.connectors.clients.office_files import OfficeContentRefusedError, OfficeRefusal

pytestmark = pytest.mark.unit


def _item(mime: str, name: str, size: int = 10) -> dict[str, Any]:
    return {"id": "f-1", "mimeType": mime, "name": name, "size": str(size)}


class TestDoorType:
    @pytest.mark.parametrize(
        ("mime", "name", "kind"),
        [
            ("application/pdf", "pv.pdf", "application/pdf"),
            ("image/jpeg", "page.jpg", "image/jpeg"),
            (
                "application/octet-stream",
                "minutes.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
            ("application/octet-stream", "scan.pdf", "application/pdf"),
            ("application/zip", "archive.zip", None),
            ("video/mp4", "film.mp4", None),
        ],
    )
    def test_the_declared_type_then_the_name(self, mime: str, name: str, kind: str | None) -> None:
        assert door_type_of(_item(mime, name)) == kind


class TestReadDriveFile:
    async def test_a_file_past_the_bound_is_refused_before_a_byte_moves(self) -> None:
        drive = MagicMock()
        drive.get_file_content = AsyncMock()
        with pytest.raises(OfficeContentRefusedError) as refused:
            await read_drive_file(
                drive,
                _item("application/pdf", "big.pdf", OFFICE_FILE_MAX_BYTES + 1),
                billing=turn_billing(uuid4(), None, "en"),
            )
        assert refused.value.refusal is OfficeRefusal.TOO_LARGE
        drive.get_file_content.assert_not_awaited()

    async def test_a_format_the_door_does_not_read_is_refused_by_its_format(self) -> None:
        with pytest.raises(OfficeContentRefusedError) as refused:
            await read_drive_file(
                MagicMock(),
                _item("application/zip", "a.zip"),
                billing=turn_billing(uuid4(), None, "en"),
            )
        assert refused.value.refusal is OfficeRefusal.NOT_THIS_FORMAT

    async def test_a_corrupt_file_is_a_refusal_never_a_crash(self) -> None:
        drive = MagicMock()
        drive.get_file_content = AsyncMock(return_value=b"%PDF-1.4 not really a pdf")
        with pytest.raises(OfficeContentRefusedError) as refused:
            await read_drive_file(
                drive,
                _item("application/pdf", "broken.pdf"),
                billing=turn_billing(uuid4(), None, "en"),
            )
        assert refused.value.refusal is OfficeRefusal.UNREADABLE

    def test_a_turns_billing_reads_the_first_pages_and_names_the_rest(self) -> None:
        billing = turn_billing(uuid4(), None, "en")
        assert billing.cut_past_limit is True
        assert billing.page_limit >= 1


class TestPreviewFields:
    def test_a_short_text_is_shown_whole(self) -> None:
        assert preview_fields(_item("text/plain", "n.txt"), b"short") == {"content": "short"}

    def test_a_long_text_states_its_cut(self) -> None:
        text = "x" * (DRIVE_FILE_PREVIEW_MAX_CHARS + 5)
        fields = preview_fields(_item("text/plain", "n.txt"), text)
        assert fields["content"] == text[:DRIVE_FILE_PREVIEW_MAX_CHARS]
        assert fields["content_total_chars"] == len(text)
        assert "read_document_tool" in fields["content_note"]

    def test_a_pdf_is_binary_and_points_to_the_reader(self) -> None:
        fields = preview_fields(_item("application/pdf", "pv.pdf"), b"\xff\xfe\x00binary")
        assert fields["content_type"] == FILE_CONTENT_TYPE_BINARY
        assert "read_document_tool" in fields["content_note"]

    def test_a_binary_nothing_reads_is_only_named(self) -> None:
        fields = preview_fields(_item("application/zip", "a.zip"), b"\xff\xfe\x00binary")
        assert fields == {"content_type": FILE_CONTENT_TYPE_BINARY}

    def test_no_content_previews_nothing(self) -> None:
        assert preview_fields(_item("text/plain", "n.txt"), None) == {}
