"""The text of a document, read by its format's reader: the one door every reader takes.

A knowledge space indexing a document, a document copied into a message, a mail's attachment, a
training source: each reads a document's words through :func:`extract_text`, keyed by MIME type
(ONE table, ``_extractors``). A zipped document declaring more, once inflated, than its caller's
ceiling is refused before its reader starts (2026-11-14). Words that are pictures — a scanned page,
a photograph — no reader here sees: ``document_reading`` adds OCR on top of this door.

Moved out of ``processing`` (2026-11-26) when OCR joined the reading: the pipeline indexes, this
module reads.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

from src.core.html_markdown import html_to_markdown
from src.core.text_decoding import decode_text, storable_text
from src.domains.document_ocr.page_tables import log_cut, page_text, table_deadline, within
from src.domains.rag_spaces.docx_text import extract_text_docx as extract_text_docx
from src.domains.rag_spaces.inflation import (
    MIB,
    ZIPPED_CONTENT_TYPES,
    InflatesTooFar,
    declared_inflated_bytes,
)
from src.domains.rag_spaces.models import RAGDocumentErrorCode
from src.domains.rag_spaces.odf_text import extract_text_odp as extract_text_odp
from src.domains.rag_spaces.odf_text import extract_text_ods as extract_text_ods
from src.domains.rag_spaces.odf_text import extract_text_odt as extract_text_odt
from src.domains.rag_spaces.text_readers import extract_text_csv as extract_text_csv
from src.domains.rag_spaces.text_readers import extract_text_html as extract_text_html
from src.domains.rag_spaces.text_readers import extract_text_json as extract_text_json
from src.domains.rag_spaces.text_readers import extract_text_plain as extract_text_plain
from src.domains.rag_spaces.text_readers import extract_text_rtf as extract_text_rtf
from src.domains.rag_spaces.text_readers import extract_text_xml as extract_text_xml

#: The MIME type of a PDF: read by its text layer here, page by page by the reading door.
PDF_CONTENT_TYPE = "application/pdf"


def extract_text_pdf(file_path: Path) -> str:
    """Extract text from PDF using PyMuPDF, each page's ruled tables kept as rows.

    The page reading is ``document_ocr.page_tables.page_text``, shared with the OCR
    reader (``document_ocr.pages.pdf_pages``): one PDF reads the same by both doors, a
    waited reading within its table budget (``page_tables.waited_reading``).
    """
    import pymupdf

    text_parts: list[str] = []
    deadline, read_plain = table_deadline(), 0
    with pymupdf.open(str(file_path)) as doc:
        for page in doc:
            tables = within(deadline)
            read_plain += not tables
            text_parts.append(page_text(page, tables=tables))
    log_cut(len(text_parts), read_plain)
    return "\n".join(text_parts)


def extract_text_pptx(file_path: Path) -> str:
    """Extract text from PPTX slides, tables, and speaker notes."""
    from pptx import Presentation

    prs = Presentation(str(file_path))
    text_parts: list[str] = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    text = paragraph.text.strip()
                    if text:
                        text_parts.append(text)
            elif shape.has_table:
                for row in shape.table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        text_parts.append("\t".join(cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                text_parts.append(notes)
    return "\n".join(text_parts)


def extract_text_xlsx(file_path: Path) -> str:
    """Extract text from XLSX spreadsheet cells, sheet by sheet."""
    from openpyxl import load_workbook

    wb = load_workbook(str(file_path), read_only=True, data_only=True)
    text_parts: list[str] = []
    for sheet in wb.worksheets:
        rows: list[str] = []
        for row in sheet.iter_rows(values_only=True):
            cells = [str(cell) if cell is not None else "" for cell in row]
            if any(c.strip() for c in cells):
                rows.append("\t".join(cells))
        if rows:
            text_parts.append(f"[{sheet.title}]\n" + "\n".join(rows))
    wb.close()
    return "\n\n".join(text_parts)


def extract_text_epub(file_path: Path) -> str:
    """Extract chapter text from EPUB in spine (reading) order."""
    import warnings

    import ebooklib  # type: ignore[import-untyped]
    from ebooklib import epub

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        book = epub.read_epub(str(file_path))

    text_parts: list[str] = []
    for item_id, _linear in book.spine:
        item = book.get_item_with_id(item_id)
        if item is None:
            continue
        if item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        html_content = decode_text(item.get_content())
        chapter_text = html_to_markdown(html_content)
        if chapter_text.strip():
            text_parts.append(chapter_text.strip())
    return "\n\n".join(text_parts)


def _extractors() -> dict[str, Callable[[Path], str]]:
    """MIME type -> its reader. ONE table: the formats a space indexes, a copied
    document carries and the chat's composer accepts are the keys of this one
    (``attachments.document_formats`` asserts it at import). Built at each call
    so a reader is looked up by name when it is needed, as it always was.
    """
    return {
        "text/plain": extract_text_plain,
        "text/markdown": extract_text_plain,
        PDF_CONTENT_TYPE: extract_text_pdf,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (
            extract_text_docx
        ),
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": (
            extract_text_pptx
        ),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": extract_text_xlsx,
        "text/csv": extract_text_csv,
        "application/rtf": extract_text_rtf,
        "text/html": extract_text_html,
        "application/vnd.oasis.opendocument.text": extract_text_odt,
        "application/vnd.oasis.opendocument.spreadsheet": extract_text_ods,
        "application/vnd.oasis.opendocument.presentation": extract_text_odp,
        "application/epub+zip": extract_text_epub,
        "application/json": extract_text_json,
        "application/xml": extract_text_xml,
        "text/xml": extract_text_xml,
    }


#: Every MIME type :func:`extract_text` reads.
EXTRACTABLE_CONTENT_TYPES: Final[frozenset[str]] = frozenset(_extractors())


def extract_text(file_path: Path, content_type: str, *, max_inflated_mb: int) -> str:
    """Extract text from a file based on its MIME type — the one door every reader takes.

    A zipped document that declares more than ``max_inflated_mb`` once inflated is refused
    before its reader starts (2026-11-14): a file sent small can inflate large. Each caller
    declares its own ceiling — the chat's attachments, a knowledge space, a mail's attachment,
    a copy — so no reader is left unbounded.

    Args:
        file_path: Path to the file on disk.
        content_type: MIME type of the file.
        max_inflated_mb: The most a zipped document may declare once inflated.

    Returns:
        Extracted text content, as the database can hold it (``storable_text``).

    Raises:
        ValueError: If content type is not supported.
        InflatesTooFar: A zipped document declares more than the ceiling.
    """
    extractor = _extractors().get(content_type)
    if not extractor:
        msg = f"Unsupported content type: {content_type}"
        raise ValueError(msg)
    if content_type in ZIPPED_CONTENT_TYPES:
        declared = declared_inflated_bytes(file_path)
        if declared is not None and declared > max_inflated_mb * MIB:
            raise InflatesTooFar(declared // MIB, max_inflated_mb)
    return storable_text(extractor(file_path))


def extraction_failure(error: Exception) -> tuple[str, RAGDocumentErrorCode]:
    """What a document whose text could not be read is marked with.

    A ceiling is not a fault of the reader: the person is told which (2026-11-14).

    Args:
        error: What the extraction raised.

    Returns:
        The stored message and the error code the screen translates.
    """
    if isinstance(error, InflatesTooFar):
        return f"Text extraction refused: {error}", RAGDocumentErrorCode.INFLATES_TOO_FAR
    return f"Text extraction failed: {error}", RAGDocumentErrorCode.EXTRACTION_FAILED


__all__ = [
    "EXTRACTABLE_CONTENT_TYPES",
    "PDF_CONTENT_TYPE",
    "extract_text",
    "extract_text_csv",
    "extract_text_docx",
    "extract_text_epub",
    "extract_text_html",
    "extract_text_json",
    "extract_text_odp",
    "extract_text_ods",
    "extract_text_odt",
    "extract_text_pdf",
    "extract_text_plain",
    "extract_text_pptx",
    "extract_text_rtf",
    "extract_text_xlsx",
    "extract_text_xml",
    "extraction_failure",
]
