"""A document joined to a message whose words are pictures, read by OCR at its upload (2026-11-26).

The upload keeps its text extraction (``AttachmentService._extract_text``): a document's text layer,
capped. A scanned PDF used to reach the model as NOTHING, a warning in a log the only trace. When a
document may hold pages of pictures (a PDF, a Word, PowerPoint, OpenDocument or EPUB file), the
reading door now reads it once more right after it is stored: its pages of pictures are transcribed
by the ``document_ocr`` slot, the first ``DOCUMENT_OCR_TURN_MAX_PAGES`` and the rest named (the
person waits for the upload), billed to the person who added it through the out-of-turn funnel
(``ocr_accounting``: route ``attachment_ocr``, source ``user``). The stored text becomes the whole
reading, capped; a document none of whose words could be read says why to the model
(``unread_line``) instead of reaching it as nothing. A document without a picture keeps the text
its upload stored, and nothing is spent on it.

A PDF's ruled tables (ADR-400 amendment 2026-12-21): the upload's own reader reads a page plain,
the door's keeps a table's rows. The door's reading of a PDF therefore stands in for the upload's
text whenever the two differ — the tables are looked for once, here, within the waited budget.
"""

from __future__ import annotations

from typing import Final

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import ATTACHMENT_OCR_TASK_TYPE
from src.domains.attachments.models import Attachment
from src.domains.attachments.repository import AttachmentRepository
from src.domains.document_ocr.page_tables import waited_reading
from src.domains.rag_spaces.document_reading import (
    DocumentReading,
    OcrBilling,
    read_document_bytes,
    unread_line,
)
from src.domains.rag_spaces.extraction import PDF_CONTENT_TYPE
from src.domains.rag_spaces.inflation import ZIPPED_CONTENT_TYPES
from src.domains.rag_spaces.ocr_accounting import OutOfTurnOcr, billed_reading

logger = structlog.get_logger(__name__)

#: The formats whose pages may be pictures; any other document's text is all it holds.
_MAY_HOLD_PICTURES: Final = frozenset({PDF_CONTENT_TYPE}) | ZIPPED_CONTENT_TYPES


async def read_pictures(
    db: AsyncSession, attachment: Attachment, data: bytes, mime_type: str
) -> None:
    """Transcribe a stored document's pages of pictures and store its whole reading.

    Never raises: a text never costs the upload, as a failed extraction never did.

    Args:
        db: The upload's session, its publication committed: nothing is held across the reading.
        attachment: The stored attachment (its owner pays).
        data: The document's bytes.
        mime_type: What the bytes are.
    """
    owner = attachment.user_id
    if owner is None or mime_type not in _MAY_HOLD_PICTURES:
        return
    request = OutOfTurnOcr(
        owner=owner,
        task_type=ATTACHMENT_OCR_TASK_TYPE,
        target_id=str(attachment.id),
        source="user",
        page_limit=settings.document_ocr_turn_max_pages,
        cut_past_limit=True,
    )

    async def read(billing: OcrBilling) -> DocumentReading:
        # Someone waits: a PDF's tables are looked for within the budget.
        with waited_reading():
            return await read_document_bytes(
                data,
                mime_type,
                max_inflated_mb=settings.attachments_max_inflated_mb,
                billing=billing,
            )

    try:
        reading, _spend = await billed_reading(request, read)
    except Exception as error:  # noqa: BLE001 — a text never costs the upload
        # Facts only (ADR-317): a reader's message may quote the document.
        logger.warning("attachment_picture_reading_failed", error_type=type(error).__name__)
        return
    text = _stored_text(reading, mime_type)
    if text is None:
        return
    capped = text[: settings.attachments_max_pdf_text_chars]
    if capped == attachment.extracted_text:
        return  # the door read nothing the upload had not
    await AttachmentRepository(db).replace_extracted_text(attachment.id, owner, capped)
    await db.commit()
    attachment.extracted_text = capped
    logger.info(
        "attachment_pictures_read",
        attachment_id=str(attachment.id),
        pages_read=len(reading.ocr_read),
        pages_unread=len(reading.unread_pages),
        refusal=reading.refusal.value if reading.refusal else None,
    )


def _stored_text(reading: DocumentReading, mime_type: str) -> str | None:
    """What the model reads now, or None when the upload's own text stands.

    The door's reading stands in when it read pictures, and for any PDF: its page reader
    keeps a ruled table's rows, which the upload's own reader reads plain.
    """
    if reading.refusal is not None:
        return unread_line(reading.refusal)
    if reading.ocr_read or reading.unread_pages or mime_type == PDF_CONTENT_TYPE:
        return reading.text.strip() or None
    return None


__all__ = ["read_pictures"]
