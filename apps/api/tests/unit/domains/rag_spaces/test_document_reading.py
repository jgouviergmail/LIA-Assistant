"""The one door through which LIA reads a document's words, by OCR where they are pictures.

The documents are real bytes (PyMuPDF, Pillow, a zip); the OCR slot is a double standing at the
door's one seam (``transcribe_pages``), answering per page. What is judged is the door's own work:
which pages are sent, in what order the words come back, how an unread page is said where it
stands, how a reader that refuses past its bound is told from one that reads the first pages,
and that a document with no picture never pays for anything, not even the reader's language.
"""

from __future__ import annotations

import io
from collections.abc import Iterable, Iterator
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from PIL import Image

from src.domains.document_ocr.pages import PageImage
from src.domains.document_ocr.transcription import OcrOutcome
from src.domains.rag_spaces import document_reading
from src.domains.rag_spaces.document_reading import (
    OcrBilling,
    ReadingRefusal,
    _spans,
    read_document_bytes,
)
from tests.helpers.pdf_tables import CLOSING, WIDGET_ROW, ruled_table_pdf

pytestmark = pytest.mark.unit

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT_PAGE = "A page whose words are words, long enough to be a text layer."


def _png(width: int = 300, height: int = 400) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def _pdf(*pages: str | None) -> bytes:
    """A PDF: each page a text (str) or a scan (None)."""
    import pymupdf

    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text is None:
            page.insert_image(page.rect, stream=_png(60, 80))
        else:
            page.insert_text((72, 72), text)
    data = bytes(doc.tobytes())
    doc.close()
    return data


def _docx(*, words: bool, pictures: int) -> bytes:
    """A real Word file: words, pasted pictures (a scan each), or both."""
    from docx import Document

    document = Document()
    if words:
        document.add_paragraph("Real words.")
    for index in range(pictures):
        # Each picture distinct: a container stores identical pictures once.
        document.add_picture(io.BytesIO(_png(600 + index, 800)))
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _billing(limit: int = 10, *, cut: bool = False, language: object = "fr") -> OcrBilling:
    return OcrBilling(
        user_id=uuid4(),
        config=None,
        language=language,  # type: ignore[arg-type]  # a callable double where a test asks
        page_limit=limit,
        cut_past_limit=cut,
    )


class _Ocr:
    """The slot's double: a text per page, or the page in ``failed`` / ``refused``."""

    def __init__(
        self, *, failed: Iterable[int] = (), refused: Iterable[int] = (), quota: bool = False
    ) -> None:
        self.failed, self.refused, self.quota = set(failed), set(refused), quota
        self.sent: list[list[int]] = []

    async def __call__(self, pages: list[PageImage], **kwargs: object) -> OcrOutcome:
        numbers = [page.number for page in pages]
        self.sent.append(numbers)
        if self.quota:
            return OcrOutcome(skipped_quota=True)
        return OcrOutcome(
            texts={n: f"OCR of page {n}" for n in numbers if n not in self.failed | self.refused},
            failed=tuple(n for n in numbers if n in self.failed),
            refused=tuple(n for n in numbers if n in self.refused),
        )


@pytest.fixture
def ocr() -> Iterator[_Ocr]:
    double = _Ocr()
    with patch.object(document_reading, "transcribe_pages", double):
        yield double


async def _read(
    data: bytes, kind: str, billing: OcrBilling | None
) -> document_reading.DocumentReading:
    return await read_document_bytes(data, kind, max_inflated_mb=100, billing=billing)


class TestPdf:
    async def test_a_pdf_of_text_sends_nothing(self, ocr: _Ocr) -> None:
        reading = await _read(_pdf(TEXT_PAGE, TEXT_PAGE), PDF, _billing())
        assert ocr.sent == []
        assert reading.refusal is None
        assert reading.text.count("words are words") == 2

    async def test_only_the_scanned_pages_are_sent_and_the_words_keep_page_order(
        self, ocr: _Ocr
    ) -> None:
        reading = await _read(
            _pdf(TEXT_PAGE, None, "Third page, a text layer again."), PDF, _billing()
        )
        assert ocr.sent == [[2]]
        assert reading.ocr_read == (2,)
        text = reading.text
        assert text.index("words are words") < text.index("OCR of page 2") < text.index("Third")

    async def test_a_page_not_read_is_said_where_it_stands(self, ocr: _Ocr) -> None:
        ocr.refused = {2}
        reading = await _read(_pdf(None, None, None), PDF, _billing())
        assert reading.ocr_refused == (2,)
        assert reading.unread_pages == (2,)
        lines = reading.text.split("\n")
        assert lines[0] == "OCR of page 1" and lines[2] == "OCR of page 3"
        assert "[Page 2: not read." in lines[1]

    async def test_a_scan_nothing_read_of_is_a_failure_when_calls_failed(self, ocr: _Ocr) -> None:
        ocr.failed = {1, 2}
        reading = await _read(_pdf(None, None), PDF, _billing())
        assert reading.refusal is ReadingRefusal.OCR_FAILED

    async def test_a_scan_nothing_read_of_is_a_refusal_when_answers_were_cut(
        self, ocr: _Ocr
    ) -> None:
        ocr.refused = {1}
        reading = await _read(_pdf(None), PDF, _billing())
        assert reading.refusal is ReadingRefusal.OCR_REFUSED

    async def test_a_space_refuses_a_scan_past_its_bound_whole(self, ocr: _Ocr) -> None:
        reading = await _read(_pdf(None, None, None), PDF, _billing(limit=2))
        assert reading.refusal is ReadingRefusal.TOO_MANY_PAGES
        assert ocr.sent == []

    async def test_a_turn_reads_the_first_pages_and_names_the_rest(self, ocr: _Ocr) -> None:
        reading = await _read(
            _pdf(None, TEXT_PAGE, None, None, None, None), PDF, _billing(limit=2, cut=True)
        )
        assert ocr.sent == [[1, 3]]
        assert reading.ocr_cut == (4, 5, 6)
        last = reading.text.rstrip().split("\n")[-1]
        assert last.startswith("[Pages 4-6: not read in this reading.")
        assert "first 2 pages" in last

    async def test_a_ceiling_in_the_way_is_quota_never_no_text(self, ocr: _Ocr) -> None:
        ocr.quota = True
        reading = await _read(_pdf(None), PDF, _billing())
        assert reading.refusal is ReadingRefusal.QUOTA


class TestWithoutOcr:
    async def test_switched_off_a_partial_scan_keeps_its_text_and_says_its_pictures(
        self, ocr: _Ocr
    ) -> None:
        with patch.object(document_reading.settings, "document_ocr_enabled", False):
            reading = await _read(_pdf(TEXT_PAGE, None), PDF, _billing())
        assert ocr.sent == []
        assert reading.ocr_off == (2,)
        assert "reading pictures is switched off" in reading.text

    async def test_switched_off_a_whole_scan_is_refused_for_it(self, ocr: _Ocr) -> None:
        with patch.object(document_reading.settings, "document_ocr_enabled", False):
            reading = await _read(_pdf(None), PDF, _billing())
        assert reading.refusal is ReadingRefusal.OCR_DISABLED

    async def test_nobody_to_bill_reads_as_switched_off(self, ocr: _Ocr) -> None:
        reading = await _read(_png(), "image/png", None)
        assert reading.refusal is ReadingRefusal.OCR_DISABLED
        assert ocr.sent == []


class TestPdfTables:
    """Both readers of a PDF page read its ruled tables as rows (ADR-400 amendment 2026-12-21)."""

    async def test_the_reading_door_without_ocr_keeps_the_rows(self) -> None:
        with patch.object(document_reading.settings, "document_ocr_enabled", False):
            reading = await read_document_bytes(
                ruled_table_pdf(), PDF, max_inflated_mb=50, billing=None
            )
        assert WIDGET_ROW in reading.text
        assert CLOSING in reading.text

    async def test_the_format_reader_keeps_the_rows(self) -> None:
        from src.domains.rag_spaces.bytes_text import extract_text_from_bytes

        text = await extract_text_from_bytes(ruled_table_pdf(), PDF, max_inflated_mb=50)
        assert "| Item | Qty | Price |" in text and "| Gadget | 2 | 8.00 |" in text


class TestPictures:
    async def test_an_image_is_read_whole(self, ocr: _Ocr) -> None:
        reading = await _read(_png(), "image/jpeg", _billing())
        assert ocr.sent == [[1]]
        assert reading.text == "OCR of page 1"

    async def test_a_document_of_words_sends_nothing(self, ocr: _Ocr) -> None:
        reading = await _read(_docx(words=True, pictures=2), DOCX, _billing())
        assert ocr.sent == []
        assert "Real words." in reading.text

    async def test_a_document_of_pasted_scans_has_its_pictures_read_in_order(
        self, ocr: _Ocr
    ) -> None:
        reading = await _read(_docx(words=False, pictures=2), DOCX, _billing())
        assert ocr.sent == [[1, 2]]
        assert reading.text == "OCR of page 1\n\nOCR of page 2"

    async def test_a_turn_names_the_pictures_it_left(self, ocr: _Ocr) -> None:
        reading = await _read(_docx(words=False, pictures=3), DOCX, _billing(limit=2, cut=True))
        assert reading.ocr_cut == (3,)
        assert reading.text.endswith(
            "[Pictures 3: not read in this reading. Only the first 2 pictures are read at a time.]"
        )

    async def test_a_document_of_neither_words_nor_pictures_has_no_text(self, ocr: _Ocr) -> None:
        reading = await _read(_docx(words=False, pictures=0), DOCX, _billing())
        assert reading.refusal is ReadingRefusal.NO_TEXT


async def test_the_readers_language_is_looked_up_only_for_a_picture(ocr: _Ocr) -> None:
    lookup = AsyncMock(return_value="it")
    await _read(_pdf(TEXT_PAGE), PDF, _billing(language=lookup))
    lookup.assert_not_awaited()
    await _read(_pdf(None), PDF, _billing(language=lookup))
    lookup.assert_awaited_once()


@pytest.mark.parametrize(
    ("numbers", "said"),
    [([9], "9"), ([3, 4, 5, 9], "3-5, 9"), ([1, 3, 4, 7, 8, 9], "1, 3-4, 7-9")],
)
def test_pages_are_named_as_spans(numbers: list[int], said: str) -> None:
    assert _spans(numbers) == said
