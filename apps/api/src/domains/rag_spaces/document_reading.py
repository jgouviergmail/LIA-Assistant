"""The one door through which LIA reads the words of a document, by OCR where they are pictures.

A scanned PDF, a photographed page, a Word file of pasted scans used to be « unreadable » wherever
LIA met one, a knowledge space included (owner request 2026-11-26). Every reader of a document now
asks HERE: the format's reader first (``extraction.extract_text``, unchanged), then, for the words
it cannot see, the ``document_ocr`` slot (``domains/document_ocr``):

- a PDF is judged page by page: only its scanned pages are read by OCR, the others keep their text
  layer, in page order;
- an image is read by OCR whole (every page of a multi-page TIFF);
- a zipped document (Word, PowerPoint, OpenDocument, EPUB) whose reader found NO word has its
  embedded pictures read by OCR, in the order its container stores them.

Whose euros: the CALLER's, through ``OcrBilling``. A turn hands its own ``RunnableConfig`` (the
turn's tracker sees every page); an out-of-turn reader hands the capture it bills through the
out-of-turn funnel (``ocr_accounting``). How many pages one reading sends is the caller's too: a
knowledge space refuses a document past ``DOCUMENT_OCR_MAX_PAGES`` whole (it never holds part of a
file in silence); a turn, where someone waits, reads the first pages and STATES the rest.

What could not be read is SAID: a page whose call failed or whose answer was refused stands in the
text as a line of its own (``document_reading_lines.txt``), the pages a turn left are named in one
line at the end, and every one of them counts in the reading; a ceiling in the way is ``quota``,
never « no text ». With ``DOCUMENT_OCR_ENABLED`` off (or nobody to bill: ``billing`` None), a
document reads as before: its text layer, its pictures unread, and said so.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Final
from uuid import UUID

import structlog
from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import DOCUMENT_OCR_IMAGE_TYPES, DOCUMENT_OCR_RENDER_MAX_EDGE
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.document_ocr.pages import (
    PageImage,
    PdfPage,
    Pictures,
    embedded_images,
    image_pages,
    pdf_pages,
    render_pdf_pages,
)
from src.domains.document_ocr.transcription import OcrOutcome, transcribe_pages
from src.domains.rag_spaces.bytes_text import extract_text_from_bytes
from src.domains.rag_spaces.extraction import PDF_CONTENT_TYPE, extract_text
from src.domains.rag_spaces.inflation import ZIPPED_CONTENT_TYPES
from src.infrastructure.async_utils import finish_owned_task

logger = structlog.get_logger(__name__)

#: Formats whose words can only be pictures: read by OCR whole.
OCR_IMAGE_TYPES: Final[frozenset[str]] = frozenset(
    kind.strip() for kind in DOCUMENT_OCR_IMAGE_TYPES.split(",") if kind.strip()
)


class ReadingRefusal(StrEnum):
    """Why a document yields no words to its reader."""

    #: Read, and no word in it, and nothing a picture.
    NO_TEXT = "no_text"
    #: Its words are pictures, and reading pictures is switched off on this instance.
    OCR_DISABLED = "ocr_disabled"
    #: More pages of pictures than the caller reads, and the caller refuses past its bound.
    TOO_MANY_PAGES = "too_many_pages"
    #: A spend ceiling stood in the way: skipped, not failed (ADR-272).
    QUOTA = "quota"
    #: Every OCR call failed (the provider raised): a later attempt may read it.
    OCR_FAILED = "ocr_failed"
    #: Every OCR answer was cut, declined or empty: read again, it would be again.
    OCR_REFUSED = "ocr_refused"


@dataclass(frozen=True, slots=True)
class DocumentReading:
    """The words of a document, what OCR read of them, and what it could not."""

    #: The text in reading order, the unread pages said where they stand ("" on a refusal).
    text: str = ""
    refusal: ReadingRefusal | None = None
    #: Pages (or embedded pictures) the OCR slot transcribed.
    ocr_read: tuple[int, ...] = ()
    #: Pages whose OCR call failed: a later attempt may read them.
    ocr_failed: tuple[int, ...] = ()
    #: Pages whose OCR answer was cut at the output budget, declined or empty.
    ocr_refused: tuple[int, ...] = ()
    #: Pages of pictures left unread because reading pictures is switched off.
    ocr_off: tuple[int, ...] = ()
    #: Pages of pictures past what this reading sends (a turn reads the first ones).
    ocr_cut: tuple[int, ...] = ()

    @property
    def unread_pages(self) -> tuple[int, ...]:
        """Every page whose words are in no reader's hands, whatever the reason."""
        return tuple(sorted({*self.ocr_failed, *self.ocr_refused, *self.ocr_off, *self.ocr_cut}))


@dataclass(frozen=True, slots=True)
class OcrBilling:
    """Whose OCR this is, how much of it one reading sends, and where its euros go."""

    #: The account billed; both ceilings see it.
    user_id: UUID | None
    #: The caller's ``RunnableConfig``: a turn's own, or an out-of-turn capture.
    config: RunnableConfig | None
    #: The reader's language (what a page holding no text is described in), or how to find it
    #: once a picture is to be read: a document with no picture never pays for the lookup.
    language: str | Callable[[], Awaitable[str]]
    #: Pages of pictures one reading sends to OCR.
    page_limit: int
    #: Past ``page_limit``: read the first pages and state the rest (True: someone waits), or
    #: refuse the document whole (False: a space never holds part of a file).
    cut_past_limit: bool = False

    async def reader_language(self) -> str:
        """The reader's language, looked up now when the caller deferred it."""
        return self.language if isinstance(self.language, str) else await self.language()


@dataclass(frozen=True, slots=True)
class _Source:
    """A document to read: its format's reader, and its bytes for the pictures."""

    extract: Callable[[str, int], Awaitable[str]]
    load: Callable[[], Awaitable[bytes]]


@lru_cache(maxsize=1)
def _lines() -> dict[str, str]:
    """The lines standing where words could not be read, read once from the store."""
    return dict(parse_prompt_sections(read_prompt_file("document_reading_lines"), 2))


def _unread(key: str, number: int) -> str:
    return _lines()[key].format(number=number)


def _spans(numbers: Iterable[int]) -> str:
    """Page numbers as spans: 3, 4, 5, 9 → « 3-5, 9 »."""
    spans: list[str] = []
    ordered = sorted(numbers)
    start = previous = ordered[0]
    for number in ordered[1:] + [0]:
        if number == previous + 1:
            previous = number
            continue
        spans.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = number
    return ", ".join(spans)


def _cut_line(key: str, cut: Sequence[int], limit: int) -> str:
    return _lines()[key].format(limit=limit, pages=_spans(cut))


#: The line a reader hands the model in place of a document of pictures none of whose words were
#: read; a document with no picture, or refused for its size, has none (its reader says why).
_UNREAD_DOCUMENT_KEYS: Final[dict[ReadingRefusal, str]] = {
    ReadingRefusal.OCR_DISABLED: "document_pictures_off",
    ReadingRefusal.QUOTA: "document_pictures_skipped",
    ReadingRefusal.OCR_FAILED: "document_pictures_failed",
    ReadingRefusal.OCR_REFUSED: "document_pictures_failed",
}


def unread_line(refusal: ReadingRefusal) -> str | None:
    """What a reader tells the model of a document of pictures it could not read, if anything.

    Args:
        refusal: Why the door yielded no word.

    Returns:
        The line, in technical English; None when the refusal is not about pictures.
    """
    key = _UNREAD_DOCUMENT_KEYS.get(refusal)
    return _lines()[key] if key is not None else None


async def read_document_file(
    file_path: Path, content_type: str, *, max_inflated_mb: int, billing: OcrBilling | None
) -> DocumentReading:
    """Read a stored document's words, by OCR where they are pictures.

    Args:
        file_path: The document on disk.
        content_type: What it IS, the reader's key.
        max_inflated_mb: The most a zipped document may declare once inflated.
        billing: Whose OCR this is and how much one reading sends; None when nobody pays for it
            (no OCR then).

    Returns:
        The reading, or why it yields no words.

    Raises:
        ValueError: No reader for the type, and it is no picture.
        InflatesTooFar: A zipped document declares more than the ceiling.
        Exception: Whatever a format's reader raises on a corrupt document.
    """

    # The file is touched by worker threads a cancellation cannot stop: each is OWNED, finished
    # before the cancellation goes on, so the file is never retired under a reader. What follows
    # works on bytes in memory, and the model calls stay cancellable.
    async def extract(kind: str, ceiling: int) -> str:
        return await finish_owned_task(
            asyncio.create_task(
                asyncio.to_thread(extract_text, file_path, kind, max_inflated_mb=ceiling)
            )
        )

    async def load() -> bytes:
        return await finish_owned_task(asyncio.create_task(asyncio.to_thread(file_path.read_bytes)))

    return await _read(_Source(extract, load), content_type, max_inflated_mb, billing)


async def read_document_bytes(
    data: bytes, content_type: str, *, max_inflated_mb: int, billing: OcrBilling | None
) -> DocumentReading:
    """Read the words of a document held in memory, by OCR where they are pictures.

    Args:
        data: The document's bytes.
        content_type: What the bytes ARE (decided by the caller from them), the reader's key.
        max_inflated_mb: The most a zipped document may declare once inflated.
        billing: Whose OCR this is and how much one reading sends; None when nobody pays for it
            (no OCR then).

    Returns:
        The reading, or why it yields no words.

    Raises:
        ValueError: No reader for the type, and it is no picture.
        InflatesTooFar: A zipped document declares more than the ceiling.
        Exception: Whatever a format's reader raises on a corrupt document.
    """

    async def extract(kind: str, ceiling: int) -> str:
        return await extract_text_from_bytes(data, kind, max_inflated_mb=ceiling)

    async def load() -> bytes:
        return data

    return await _read(_Source(extract, load), content_type, max_inflated_mb, billing)


async def _read(
    source: _Source, content_type: str, max_inflated_mb: int, billing: OcrBilling | None
) -> DocumentReading:
    if billing is None or not settings.document_ocr_enabled:
        return await _read_without_ocr(source, content_type, max_inflated_mb)
    if content_type in OCR_IMAGE_TYPES:
        pictures = await asyncio.to_thread(
            image_pages,
            await source.load(),
            DOCUMENT_OCR_RENDER_MAX_EDGE,
            billing.page_limit,
            keep_first=billing.cut_past_limit,
        )
        return await _transcribed(pictures, billing, unread_key="unread_page", cut_key="cut_pages")
    if content_type == PDF_CONTENT_TYPE:
        return await _read_pdf(await source.load(), billing)
    text = await source.extract(content_type, max_inflated_mb)
    if text.strip():
        return DocumentReading(text)
    if content_type not in ZIPPED_CONTENT_TYPES:
        return DocumentReading(refusal=ReadingRefusal.NO_TEXT)
    pictures = await asyncio.to_thread(
        embedded_images,
        await source.load(),
        DOCUMENT_OCR_RENDER_MAX_EDGE,
        billing.page_limit,
        keep_first=billing.cut_past_limit,
    )
    if pictures.total == 0:
        return DocumentReading(refusal=ReadingRefusal.NO_TEXT)
    return await _transcribed(
        pictures, billing, unread_key="unread_picture", cut_key="cut_pictures"
    )


async def _read_without_ocr(
    source: _Source, content_type: str, max_inflated_mb: int
) -> DocumentReading:
    """A document read by its format's reader alone: its pictures said unread, never guessed."""
    if content_type in OCR_IMAGE_TYPES:
        return DocumentReading(refusal=ReadingRefusal.OCR_DISABLED)
    if content_type == PDF_CONTENT_TYPE:
        pages = await asyncio.to_thread(pdf_pages, await source.load())
        scanned = _scanned(pages)
        if not scanned:
            return _plain(pages)
        if not _layer_has_words(pages):
            return DocumentReading(refusal=ReadingRefusal.OCR_DISABLED, ocr_off=scanned)
        return DocumentReading(_merged(pages, {}, "unread_page_off"), ocr_off=scanned)
    text = await source.extract(content_type, max_inflated_mb)
    if text.strip():
        return DocumentReading(text)
    return DocumentReading(refusal=ReadingRefusal.NO_TEXT)


def _scanned(pages: Sequence[PdfPage]) -> tuple[int, ...]:
    return tuple(number for number, page in enumerate(pages, start=1) if page.needs_ocr)


def _layer_has_words(pages: Sequence[PdfPage]) -> bool:
    return any(page.text.strip() for page in pages if not page.needs_ocr)


def _plain(pages: Sequence[PdfPage]) -> DocumentReading:
    text = "\n".join(page.text for page in pages)
    if text.strip():
        return DocumentReading(text)
    return DocumentReading(refusal=ReadingRefusal.NO_TEXT)


async def _read_pdf(data: bytes, billing: OcrBilling) -> DocumentReading:
    """A PDF, page by page: its text layer, and its scanned pages read by OCR."""
    pages = await asyncio.to_thread(pdf_pages, data)
    scanned = _scanned(pages)
    if not scanned:
        return _plain(pages)
    limit = billing.page_limit
    if len(scanned) > limit and not billing.cut_past_limit:
        return DocumentReading(refusal=ReadingRefusal.TOO_MANY_PAGES)
    sent, cut = scanned[:limit], scanned[limit:]
    images = await asyncio.to_thread(render_pdf_pages, data, sent, DOCUMENT_OCR_RENDER_MAX_EDGE)
    outcome = await _transcribe(images, billing)
    if outcome.skipped_quota:
        return DocumentReading(refusal=ReadingRefusal.QUOTA)
    if not outcome.texts and not _layer_has_words(pages):
        return DocumentReading(refusal=_nothing_read(outcome))
    text = _merged(pages, outcome.texts, "unread_page", left=frozenset(cut))
    if cut:
        text = f"{text}\n{_cut_line('cut_pages', cut, limit)}"
    return DocumentReading(
        text,
        ocr_read=tuple(sorted(outcome.texts)),
        ocr_failed=outcome.failed,
        ocr_refused=outcome.refused,
        ocr_cut=cut,
    )


def _merged(
    pages: Sequence[PdfPage],
    read: dict[int, str],
    unread_key: str,
    *,
    left: frozenset[int] = frozenset(),
) -> str:
    """The pages in order: a text layer as extracted, a scan as read, or the line saying not.

    A page this reading LEFT (past the turn's limit) is named once, at the end, by the caller.
    """
    parts: list[str] = []
    for number, page in enumerate(pages, start=1):
        if not page.needs_ocr:
            parts.append(page.text)
        elif number not in left:
            parts.append(read.get(number) or _unread(unread_key, number))
    return "\n".join(parts)


async def _transcribed(
    pictures: Pictures, billing: OcrBilling, *, unread_key: str, cut_key: str
) -> DocumentReading:
    """A document made of pictures: each read by OCR, the unread ones said where they stand."""
    if pictures.total is None:
        return DocumentReading(refusal=ReadingRefusal.TOO_MANY_PAGES)
    outcome = await _transcribe(pictures.pages, billing)
    if outcome.skipped_quota:
        return DocumentReading(refusal=ReadingRefusal.QUOTA)
    if not outcome.texts:
        return DocumentReading(refusal=_nothing_read(outcome))
    cut = tuple(range(len(pictures.pages) + 1, pictures.total + 1))
    parts = [
        outcome.texts.get(page.number) or _unread(unread_key, page.number)
        for page in pictures.pages
    ]
    if cut:
        parts.append(_cut_line(cut_key, cut, billing.page_limit))
    return DocumentReading(
        "\n\n".join(parts),
        ocr_read=tuple(sorted(outcome.texts)),
        ocr_failed=outcome.failed,
        ocr_refused=outcome.refused,
        ocr_cut=cut,
    )


async def _transcribe(pages: Sequence[PageImage], billing: OcrBilling) -> OcrOutcome:
    outcome = await transcribe_pages(
        pages,
        user_id=billing.user_id,
        language=await billing.reader_language(),
        config=billing.config,
    )
    logger.info(
        "document_reading_ocr",
        pages=len(pages),
        read=len(outcome.texts),
        failed=len(outcome.failed),
        refused=len(outcome.refused),
        skipped_quota=outcome.skipped_quota,
    )
    return outcome


def _nothing_read(outcome: OcrOutcome) -> ReadingRefusal:
    """Why a document of pictures yields no word: a failure may pass, a refusal would repeat."""
    return ReadingRefusal.OCR_FAILED if outcome.failed else ReadingRefusal.OCR_REFUSED


__all__ = [
    "OCR_IMAGE_TYPES",
    "DocumentReading",
    "OcrBilling",
    "ReadingRefusal",
    "read_document_bytes",
    "read_document_file",
    "unread_line",
]
