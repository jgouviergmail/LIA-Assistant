"""A knowledge space reads its documents through the door, OCR billed to their owner (2026-11-26).

The indexing runs out of turn (an upload, a Drive sync, a recovery): the reading goes through
``ocr_accounting.billed_reading`` under the route ``space_ocr``, its ``source`` ``user`` for what
the person added and ``scheduled`` for what a source the space follows brought in. A space never
holds part of a file in silence: a document with more pages of pictures than
``DOCUMENT_OCR_MAX_PAGES`` is refused whole, never cut. What the reading read and cost is returned
for the document's row, beside the embedding's.

A refusal is told by its code; a ceiling in the way defers the document (``UsageLimitExceededError``,
the pipeline's pause), and a reading whose every OCR call failed is retried by the durable job
(:class:`OcrUnavailable`): a failure may pass, a refusal would repeat.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Literal

from src.core.config import settings
from src.core.constants import DOCUMENT_OCR_LLM_TYPE, SPACE_OCR_TASK_TYPE
from src.core.exceptions import UsageLimitExceededError
from src.domains.rag_spaces.document_reading import (
    DocumentReading,
    OcrBilling,
    ReadingRefusal,
    read_document_file,
)
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentErrorCode, RAGDocumentSourceType
from src.domains.rag_spaces.ocr_accounting import OcrSpend, OutOfTurnOcr, billed_reading

#: The sources a space FOLLOWS: what they bring in, the person asked for once (``scheduled``).
_FOLLOWED_SOURCES: Final = frozenset({RAGDocumentSourceType.DRIVE, RAGDocumentSourceType.MAIL})

#: Refusals that are a permanent fault of the document: the technical message kept for support,
#: and the code the person is told. QUOTA and OCR_FAILED are not here: they are not permanent.
PERMANENT_REFUSALS: Final[dict[ReadingRefusal, tuple[str, RAGDocumentErrorCode]]] = {
    ReadingRefusal.NO_TEXT: ("No text content extracted", RAGDocumentErrorCode.NO_TEXT_CONTENT),
    ReadingRefusal.OCR_DISABLED: (
        "Its words are pictures and reading pictures is switched off",
        RAGDocumentErrorCode.OCR_DISABLED,
    ),
    ReadingRefusal.TOO_MANY_PAGES: (
        "More pages of pictures than DOCUMENT_OCR_MAX_PAGES",
        RAGDocumentErrorCode.OCR_TOO_MANY_PAGES,
    ),
    ReadingRefusal.OCR_REFUSED: (
        "OCR answered no page: every answer was cut, declined or empty",
        RAGDocumentErrorCode.OCR_UNREADABLE,
    ),
}


class OcrUnavailable(Exception):
    """Every OCR call of a document failed: transient, the durable job retries it (bounded)."""


@dataclass(frozen=True, slots=True)
class IndexedReading:
    """A document's words, ready to split, and what reading them read and cost."""

    text: str
    #: Why the document yields nothing to index, with the code the person is told; or None.
    refusal: tuple[str, RAGDocumentErrorCode] | None
    ocr_pages: int = 0
    ocr_unread_pages: int = 0
    spend: OcrSpend = field(default_factory=OcrSpend)

    def columns(self) -> dict[str, object]:
        """The document row's OCR facts, written with its status."""
        return {
            "ocr_pages": self.ocr_pages,
            "ocr_unread_pages": self.ocr_unread_pages,
            "ocr_tokens": self.spend.tokens,
            "ocr_cost_eur": self.spend.cost_eur,
        }


async def read_for_indexing(
    document: RAGDocument, file_path: Path, content_type: str, *, max_inflated_mb: int
) -> IndexedReading:
    """Read a space's document through the door, its OCR billed to the account that owns it.

    Args:
        document: The row being indexed (its owner pays; its source says who asked).
        file_path: The stored original.
        content_type: Its MIME type.
        max_inflated_mb: The most a zipped document may declare once inflated (the space's).

    Returns:
        The words to split, or why there are none; and what OCR read and cost.

    Raises:
        UsageLimitExceededError: A ceiling stood in the way: the document waits (deferred).
        OcrUnavailable: Every OCR call failed: the durable job retries it.
        Exception: Whatever the format's reader raises (the caller names the failure).
    """

    async def read(billing: OcrBilling | None) -> DocumentReading:
        return await read_document_file(
            file_path, content_type, max_inflated_mb=max_inflated_mb, billing=billing
        )

    owner = document.user_id
    if owner is None:
        # A system space's document (shipped Markdown): nobody to bill, so no OCR is offered.
        return _indexed(await read(None), OcrSpend())
    source: Literal["user", "scheduled"] = (
        "scheduled" if document.source_type in _FOLLOWED_SOURCES else "user"
    )
    request = OutOfTurnOcr(
        owner=owner,
        task_type=SPACE_OCR_TASK_TYPE,
        target_id=str(document.id),
        source=source,
        page_limit=settings.document_ocr_max_pages,
    )
    reading, spend = await billed_reading(request, read)
    if reading.refusal is ReadingRefusal.QUOTA:
        raise UsageLimitExceededError(limit_name=DOCUMENT_OCR_LLM_TYPE, reason="OCR skipped")
    if reading.refusal is ReadingRefusal.OCR_FAILED:
        raise OcrUnavailable("every OCR call failed")
    return _indexed(reading, spend)


def _indexed(reading: DocumentReading, spend: OcrSpend) -> IndexedReading:
    return IndexedReading(
        text=reading.text,
        refusal=PERMANENT_REFUSALS[reading.refusal] if reading.refusal is not None else None,
        ocr_pages=len(reading.ocr_read),
        ocr_unread_pages=len(reading.unread_pages),
        spend=spend,
    )


__all__ = ["PERMANENT_REFUSALS", "IndexedReading", "OcrUnavailable", "read_for_indexing"]
