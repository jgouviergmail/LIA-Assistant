"""Document OCR configuration (owner request 2026-11-26).

Every document whose words are pictures (a scanned PDF, a photographed page, a Word file of pasted
scans) is read by the ``document_ocr`` slot through one door, ``rag_spaces/document_reading``. The
model is the admin's (``LLM_TYPES_REGISTRY``); these settings bound what one document may send.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    DOCUMENT_OCR_CONCURRENCY_DEFAULT,
    DOCUMENT_OCR_ENABLED_DEFAULT,
    DOCUMENT_OCR_MAX_PAGES_DEFAULT,
    DOCUMENT_OCR_TURN_MAX_PAGES_DEFAULT,
)


class DocumentOcrSettings(BaseSettings):
    """Settings for reading documents with no text by OCR."""

    document_ocr_enabled: bool = Field(
        default=DOCUMENT_OCR_ENABLED_DEFAULT,
        description=(
            "Read by OCR the documents whose words are pictures (scanned PDF pages, images, "
            "documents of pasted scans) wherever LIA reads a document: knowledge spaces, the "
            "drive, attachments. Off: such a document is said unreadable, as before."
        ),
    )
    document_ocr_max_pages: int = Field(
        default=DOCUMENT_OCR_MAX_PAGES_DEFAULT,
        ge=1,
        le=1000,
        description=(
            "Most pages of pictures of ONE document a knowledge space reads by OCR. Each page is "
            "one paid model call; past this, the document is refused with its bound (a space "
            "never holds part of a file in silence)."
        ),
    )
    document_ocr_turn_max_pages: int = Field(
        default=DOCUMENT_OCR_TURN_MAX_PAGES_DEFAULT,
        ge=1,
        le=100,
        description=(
            "Pages of pictures ONE reading sends to OCR while someone waits (the assistant "
            "reading a file, a document joined to a message): the first pages are read, the "
            "others named in the text."
        ),
    )
    document_ocr_concurrency: int = Field(
        default=DOCUMENT_OCR_CONCURRENCY_DEFAULT,
        ge=1,
        le=16,
        description="Pages of one document read at once by the OCR slot.",
    )
