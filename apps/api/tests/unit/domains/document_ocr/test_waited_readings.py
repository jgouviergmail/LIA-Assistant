"""Every reading someone waits for reads its PDFs within the table budget.

Owner arbitration 2026-12-21: a PDF's ruled tables cost up to seconds on the production
host, so a reading a person waits for — a mail attachment, a Drive file, a document
joined to a message, a copy's text — looks for tables for
``PDF_TABLE_WAITED_SECONDS`` at most (``page_tables.waited_reading``); a space's indexing
reads every table. Each test asks the call site's own reader what budget it ran under.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.core.constants import PDF_TABLE_WAITED_SECONDS
from src.domains.agents.emails import attachment_content
from src.domains.agents.tools import drive_file_reading
from src.domains.attachments import copy_store, picture_text
from src.domains.connectors.clients.email_attachments import EmailAttachmentContent
from src.domains.document_ocr.page_tables import waited_seconds
from src.domains.rag_spaces.document_reading import DocumentReading, OcrBilling

pytestmark = pytest.mark.unit

PDF = "application/pdf"


class _Reader:
    """A reader double recording the table budget each call ran under."""

    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.budgets: list[float | None] = []

    async def read_bytes(self, *args: Any, **kwargs: Any) -> object:
        self.budgets.append(waited_seconds())
        return self.answer

    def extract(self, *args: Any, **kwargs: Any) -> object:
        self.budgets.append(waited_seconds())
        return self.answer


async def test_a_mail_attachment_is_read_for_someone_who_waits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reader = _Reader(DocumentReading("words"))
    monkeypatch.setattr(attachment_content, "read_document_bytes", reader.read_bytes)
    await attachment_content.read_attachment(
        EmailAttachmentContent("a.pdf", PDF, b"%PDF-1.4"),
        question=None,
        language="en",
        user_id=str(uuid4()),
        config=None,
        max_pages=4,
        max_edge=800,
    )
    assert reader.budgets == [PDF_TABLE_WAITED_SECONDS]


async def test_a_drive_file_is_read_for_someone_who_waits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reader = _Reader(DocumentReading("words"))
    monkeypatch.setattr(drive_file_reading, "read_document_bytes", reader.read_bytes)
    drive = MagicMock()
    drive.get_file_content = AsyncMock(return_value=b"%PDF-1.4")
    await drive_file_reading.read_drive_file(
        drive,
        {"id": "f", "name": "a.pdf", "mimeType": PDF, "size": "10"},
        billing=drive_file_reading.turn_billing(uuid4(), None, "en"),
    )
    assert reader.budgets == [PDF_TABLE_WAITED_SECONDS]


async def test_a_document_joined_to_a_message_is_read_for_someone_who_waits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reader = _Reader(DocumentReading("words"))
    monkeypatch.setattr(picture_text, "read_document_bytes", reader.read_bytes)

    async def billed(
        request: object, read: Callable[[OcrBilling], Awaitable[DocumentReading]]
    ) -> tuple[DocumentReading, None]:
        billing = OcrBilling(user_id=uuid4(), config=None, language="en", page_limit=1)
        return await read(billing), None

    monkeypatch.setattr(picture_text, "billed_reading", billed)
    # The upload stored the same words: the door has nothing to replace.
    attachment = MagicMock(user_id=uuid4(), extracted_text="words")
    await picture_text.read_pictures(AsyncMock(), attachment, b"%PDF-1.4", PDF)
    assert reader.budgets == [PDF_TABLE_WAITED_SECONDS]


def test_a_copys_text_is_read_for_someone_who_waits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    reader = _Reader("words")
    monkeypatch.setattr(copy_store, "extract_text", reader.extract)
    source = tmp_path / "source.pdf"
    source.write_bytes(b"%PDF-1.4")
    copy_store.copy_and_extract(source, tmp_path / "copy" / "a.pdf", PDF, 100)
    assert reader.budgets == [PDF_TABLE_WAITED_SECONDS]
