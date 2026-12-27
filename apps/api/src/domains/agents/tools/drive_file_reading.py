"""A drive's file its drive does not open as words, read through the one reading door (2026-11-26).

A PDF, a picture, a Word file on Google Drive, an OpenDocument: the drive serves bytes, and the
reading door (``rag_spaces.document_reading``) reads them — their text layer, and by OCR the pages
whose words are pictures, on the TURN's config (the turn's tracker sees every page:
``LLM_SPEND_ROADS``, TURN), the first ``DOCUMENT_OCR_TURN_MAX_PAGES`` pages of pictures in this
turn and the rest named in the text. A file is bounded before a byte moves; a refusal is a code and
a sentence in technical English (ADR-256), never a guess.
"""

from __future__ import annotations

from typing import Any, Final
from uuid import UUID

from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import DRIVE_FILE_PREVIEW_MAX_CHARS, OFFICE_FILE_MAX_BYTES
from src.core.document_types import plain_type, reading_type
from src.domains.agents.constants import FILE_CONTENT_TYPE_BINARY
from src.domains.connectors.clients.office_files import OfficeContentRefusedError, OfficeRefusal
from src.domains.document_ocr.page_tables import waited_reading
from src.domains.rag_spaces.document_reading import (
    OCR_IMAGE_TYPES,
    DocumentReading,
    OcrBilling,
    ReadingRefusal,
    read_document_bytes,
)
from src.domains.rag_spaces.extraction import EXTRACTABLE_CONTENT_TYPES
from src.domains.rag_spaces.inflation import InflatesTooFar

#: What the door reads from bytes: every extracted format, and the pictures OCR reads.
_DOOR_READS: Final = EXTRACTABLE_CONTENT_TYPES | OCR_IMAGE_TYPES

#: What a tool answers when the door yields no words, as ``error`` and ``message``.
READING_REFUSALS: Final[dict[ReadingRefusal, tuple[str, str]]] = {
    ReadingRefusal.NO_TEXT: ("document_has_no_text", "The file holds no text to read."),
    ReadingRefusal.OCR_DISABLED: (
        "document_pictures_not_read",
        "The file's words are pictures, and reading pictures is switched off on this instance.",
    ),
    ReadingRefusal.TOO_MANY_PAGES: (
        "document_too_many_pages",
        "The file holds more pages of pictures than one reading sends.",
    ),
    ReadingRefusal.QUOTA: (
        "document_reading_skipped_quota",
        "A spend ceiling stopped reading the file's pictures: say so, never guess its content.",
    ),
    ReadingRefusal.OCR_FAILED: (
        "document_reading_failed",
        "Reading the file's pictures failed; a later attempt may succeed.",
    ),
    ReadingRefusal.OCR_REFUSED: (
        "document_pictures_unreadable",
        "The file's pictures could not be transcribed (too dense, illegible, or declined).",
    ),
}


def door_type_of(item: dict[str, Any]) -> str | None:
    """The type the door reads a drive's file as, or None when it reads no such file.

    Args:
        item: The drive's item (``mimeType``, ``name``).

    Returns:
        The declared type when the door reads it, else what the file's name says; None otherwise.
    """
    declared = plain_type(str(item.get("mimeType") or ""))
    if declared in _DOOR_READS:
        return declared
    named = reading_type(declared, str(item.get("name") or ""))
    return named if named in _DOOR_READS else None


def preview_fields(item: dict[str, Any], content: bytes | str | None) -> dict[str, Any]:
    """What a files listing shows of a file's words: a preview, its cut stated, never silent.

    Args:
        item: The drive's item (what the file is).
        content: Its bytes or exported text, None when not fetched.

    Returns:
        ``content`` (whole, or its first part with ``content_total_chars`` and a note), or the
        binary marker the card names, with a note when ``read_document_tool`` reads the file.
    """
    if not content:
        return {}
    if isinstance(content, bytes):
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            fields: dict[str, Any] = {"content_type": FILE_CONTENT_TYPE_BINARY}
            if door_type_of(item) is not None:
                fields["content_note"] = "Not text: read_document_tool reads this file's words."
            return fields
    else:
        text = content
    if len(text) <= DRIVE_FILE_PREVIEW_MAX_CHARS:
        return {"content": text}
    return {
        "content": text[:DRIVE_FILE_PREVIEW_MAX_CHARS],
        "content_total_chars": len(text),
        "content_note": (
            f"Only the first {DRIVE_FILE_PREVIEW_MAX_CHARS} of {len(text)} characters: "
            "read_document_tool reads the whole file, in windows."
        ),
    }


def turn_billing(user_id: UUID, config: RunnableConfig | None, language: str) -> OcrBilling:
    """The billing of a reading in a turn: the turn's config, its bound, the rest named."""
    return OcrBilling(
        user_id=user_id,
        config=config,
        language=language,
        page_limit=settings.document_ocr_turn_max_pages,
        cut_past_limit=True,
    )


async def read_drive_file(
    drive: Any, item: dict[str, Any], *, billing: OcrBilling
) -> DocumentReading:
    """Download a drive's file, bounded, and read it through the door.

    Args:
        drive: The open drive client (Google Drive or OneDrive: the same file contract).
        item: The file's item, as the drive described it.
        billing: The turn's billing (``turn_billing``).

    Returns:
        The reading, or why it yields no words.

    Raises:
        OfficeContentRefusedError: The door reads no such file, it is past the bound, or its
            bytes cannot be read.
    """
    kind = door_type_of(item)
    if kind is None:
        raise OfficeContentRefusedError(OfficeRefusal.NOT_THIS_FORMAT)
    size = int(item.get("size") or 0)
    if size > OFFICE_FILE_MAX_BYTES:
        raise OfficeContentRefusedError(OfficeRefusal.TOO_LARGE)
    data = await drive.get_file_content(
        str(item.get("id") or ""), max_size_bytes=OFFICE_FILE_MAX_BYTES, known_size=size
    )
    if data is None:
        raise OfficeContentRefusedError(OfficeRefusal.TOO_LARGE)
    try:
        # Someone waits: a PDF's tables are looked for within the budget.
        with waited_reading():
            return await read_document_bytes(
                data, kind, max_inflated_mb=settings.attachments_max_inflated_mb, billing=billing
            )
    except InflatesTooFar as error:
        raise OfficeContentRefusedError(OfficeRefusal.TOO_LARGE) from error
    except Exception as error:  # noqa: BLE001 — a corrupt file is a refusal, never a crash
        # Told by its code alone: a reader's words may quote the document (ADR-317).
        raise OfficeContentRefusedError(OfficeRefusal.UNREADABLE) from error


__all__ = ["READING_REFUSALS", "door_type_of", "preview_fields", "read_drive_file", "turn_billing"]
