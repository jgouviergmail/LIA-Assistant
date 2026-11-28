"""A document held as bytes is read by the one extraction door, and leaves nothing on disk.

A downloaded mail attachment is bytes; the readers read files (``processing.extract_text``).
What must hold: the text of a real Word and PDF document comes back; the ceiling the CALLER
declares reaches the door (a document padded past it is refused before its reader starts); and
the temporary file the reader needed is gone whether the reader answered or raised.
"""

from __future__ import annotations

import io
import tempfile
import zipfile
from pathlib import Path

import pytest

from src.domains.rag_spaces.bytes_text import extract_text_from_bytes
from src.domains.rag_spaces.inflation import MIB, InflatesTooFar

pytestmark = pytest.mark.unit

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _docx(text: str, *, padding_mb: int = 0) -> bytes:
    import docx

    document = docx.Document()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    if padding_mb:
        with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/padding.bin", b"\x00" * (padding_mb * MIB))
    return buffer.getvalue()


def _pdf(text: str) -> bytes:
    import pymupdf

    document = pymupdf.open()
    document.new_page().insert_text((72, 72), text)
    return bytes(document.tobytes())


async def test_the_text_of_a_word_and_a_pdf_document_comes_back() -> None:
    word = await extract_text_from_bytes(_docx("Facture F-311"), DOCX, max_inflated_mb=10)
    pdf = await extract_text_from_bytes(
        _pdf("Net a payer 186,00"), "application/pdf", max_inflated_mb=10
    )
    assert "Facture F-311" in word
    assert "Net a payer 186,00" in pdf


async def test_the_callers_ceiling_reaches_the_door() -> None:
    padded = _docx("Quarterly notes", padding_mb=2)
    assert len(padded) < 100 * 1024, "what was sent is small"
    with pytest.raises(InflatesTooFar):
        await extract_text_from_bytes(padded, DOCX, max_inflated_mb=1)
    assert "Quarterly notes" in await extract_text_from_bytes(padded, DOCX, max_inflated_mb=3)


async def test_nothing_is_left_on_disk_whether_the_reader_answers_or_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    await extract_text_from_bytes(_docx("kept"), DOCX, max_inflated_mb=10)
    with pytest.raises(ValueError, match="Unsupported"):
        await extract_text_from_bytes(b"\x00\x01", "application/zip", max_inflated_mb=10)
    with pytest.raises(InflatesTooFar):
        await extract_text_from_bytes(_docx("x", padding_mb=2), DOCX, max_inflated_mb=1)

    assert list(tmp_path.iterdir()) == []
