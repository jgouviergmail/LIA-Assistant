"""A document joined to a message whose words are pictures, read by OCR at its upload (2026-11-26).

The PDFs are real bytes; the OCR slot is a double at the reading door's seam and the funnel a
double at the accountant's. What is judged: a scan's words become what the model reads, billed to
the uploader under ``attachment_ocr``; a document without a picture keeps the text its upload
stored and costs nothing; a document none of whose words were read says why instead of reaching
the model as nothing; nothing here ever costs the upload.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from PIL import Image

from src.domains.attachments import picture_text
from src.domains.attachments.picture_text import read_pictures
from src.domains.attachments.service import AttachmentService
from src.domains.document_ocr.transcription import OcrOutcome
from src.domains.rag_spaces import document_reading, ocr_accounting
from tests.helpers.pdf_tables import CLOSING, WIDGET_ROW, ruled_table_pdf

pytestmark = pytest.mark.unit

PDF = "application/pdf"


def _kwargs(mock: AsyncMock) -> dict[str, Any]:
    """The keywords of a double's last awaited call (it must have been awaited)."""
    call = mock.await_args
    assert call is not None
    return dict(call.kwargs)


def _args(mock: AsyncMock) -> tuple[Any, ...]:
    """The positional arguments of a double's last awaited call."""
    call = mock.await_args
    assert call is not None
    return tuple(call.args)


def _pdf(*pages: str | None) -> bytes:
    import pymupdf

    buffer = io.BytesIO()
    Image.new("RGB", (60, 80), "white").save(buffer, format="PNG")
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text is None:
            page.insert_image(page.rect, stream=buffer.getvalue())
        else:
            page.insert_text((72, 72), text)
    data = bytes(doc.tobytes())
    doc.close()
    return data


@pytest.fixture
def ledger() -> Iterator[AsyncMock]:
    with (
        patch.object(ocr_accounting, "bill_captured_usage", new_callable=AsyncMock) as bill,
        patch.object(ocr_accounting, "slot_model", return_value="ocr-model"),
        patch.object(ocr_accounting, "_language_of", AsyncMock(return_value="fr")),
    ):
        yield bill


@pytest.fixture
def repository() -> Iterator[MagicMock]:
    repo = MagicMock()
    repo.replace_extracted_text = AsyncMock()
    with patch.object(picture_text, "AttachmentRepository", return_value=repo):
        yield repo


def _attachment(owner: bool = True) -> MagicMock:
    return MagicMock(id=uuid4(), user_id=uuid4() if owner else None, extracted_text=None)


def _uploaded(data: bytes) -> MagicMock:
    """A PDF's attachment as its upload stored it: its text layer, read plain and capped."""
    cap = picture_text.settings.attachments_max_pdf_text_chars
    text = AttachmentService._extract_pdf_text(data, cap)
    return MagicMock(id=uuid4(), user_id=uuid4(), extracted_text=text)


async def test_a_scans_words_become_what_the_model_reads_billed_to_the_uploader(
    ledger: AsyncMock, repository: MagicMock
) -> None:
    attachment, db = _attachment(), AsyncMock()
    transcribe = AsyncMock(return_value=OcrOutcome(texts={1: "Facture n° 42"}))
    with patch.object(document_reading, "transcribe_pages", transcribe):
        await read_pictures(db, attachment, _pdf(None), PDF)

    repository.replace_extracted_text.assert_awaited_once_with(
        attachment.id, attachment.user_id, "Facture n° 42"
    )
    db.commit.assert_awaited_once()
    assert attachment.extracted_text == "Facture n° 42"
    kwargs = _kwargs(ledger)
    assert kwargs["task_type"] == "attachment_ocr"
    assert kwargs["source"] == "user"
    assert kwargs["user_id"] == attachment.user_id
    assert _kwargs(transcribe)["language"] == "fr"


async def test_a_document_without_a_picture_keeps_its_upload_text(
    ledger: AsyncMock, repository: MagicMock
) -> None:
    data = _pdf("A page of words.")
    transcribe = AsyncMock()
    with patch.object(document_reading, "transcribe_pages", transcribe):
        await read_pictures(AsyncMock(), _uploaded(data), data, PDF)

    transcribe.assert_not_awaited()
    repository.replace_extracted_text.assert_not_awaited()


async def test_a_pdfs_ruled_table_reaches_the_model_as_rows(
    ledger: AsyncMock, repository: MagicMock
) -> None:
    """The upload's own reader reads a page plain; the door's reading keeps the rows, and
    it is the one the model reads — nothing sent to OCR."""
    data = ruled_table_pdf()
    attachment = _uploaded(data)
    assert WIDGET_ROW not in attachment.extracted_text
    transcribe = AsyncMock()
    with patch.object(document_reading, "transcribe_pages", transcribe):
        await read_pictures(AsyncMock(), attachment, data, PDF)

    stored = _args(repository.replace_extracted_text)[2]
    assert WIDGET_ROW in stored and CLOSING in stored
    assert attachment.extracted_text == stored
    transcribe.assert_not_awaited()


async def test_a_scan_none_of_whose_words_were_read_says_why(
    ledger: AsyncMock, repository: MagicMock
) -> None:
    attachment = _attachment()
    with patch.object(
        document_reading,
        "transcribe_pages",
        AsyncMock(return_value=OcrOutcome(skipped_quota=True)),
    ):
        await read_pictures(AsyncMock(), attachment, _pdf(None), PDF)

    stored = _args(repository.replace_extracted_text)[2]
    assert stored.startswith("[Not read: the words of this document are pictures")
    assert "spend ceiling" in stored


async def test_a_format_that_holds_no_picture_is_left_alone(
    ledger: AsyncMock, repository: MagicMock
) -> None:
    await read_pictures(AsyncMock(), _attachment(), b"a,b\n1,2\n", "text/csv")
    ledger.assert_not_awaited()
    repository.replace_extracted_text.assert_not_awaited()


async def test_a_reading_that_breaks_never_costs_the_upload(
    ledger: AsyncMock, repository: MagicMock
) -> None:
    with patch.object(
        picture_text, "read_document_bytes", AsyncMock(side_effect=RuntimeError("corrupt"))
    ):
        await read_pictures(AsyncMock(), _attachment(), b"%PDF-1.4 broken", PDF)
    repository.replace_extracted_text.assert_not_awaited()


async def test_a_long_scan_is_read_to_the_bound_and_the_rest_named(
    ledger: AsyncMock, repository: MagicMock
) -> None:
    transcribe = AsyncMock(return_value=OcrOutcome(texts={1: "one", 2: "two"}))
    with (
        patch.object(document_reading, "transcribe_pages", transcribe),
        patch.object(picture_text.settings, "document_ocr_turn_max_pages", 2),
    ):
        await read_pictures(AsyncMock(), _attachment(), _pdf(None, None, None), PDF)

    assert [page.number for page in _args(transcribe)[0]] == [1, 2]
    stored = _args(repository.replace_extracted_text)[2]
    assert stored.startswith("one\ntwo")
    assert "[Pages 3: not read in this reading." in stored
