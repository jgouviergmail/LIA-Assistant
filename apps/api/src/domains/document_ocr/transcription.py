"""Pages read by the ``document_ocr`` slot, one call per page (owner request 2026-11-26).

One call per page keeps each answer bounded by the slot's own output budget and lets a page that
fails be named while the others are kept. Two ways a page goes unread, never confused: the call
FAILED (the provider raised: transient, a later attempt may read it) or the answer was REFUSED (cut
at the output budget — a refusal, never a rescue: ADR-275 — or empty: the same page would be cut
again). Pages are read a few at a time (``document_ocr_concurrency``).

Whose euros these are is the caller's: in a turn its ``RunnableConfig`` carries the turn's tracker;
out of turn the caller hands the config of the accounting it opened (the indexing's capture, billed
through the out-of-turn funnel). A ceiling that stands in the way ends the reading as SKIPPED, never
as failed (ADR-272): before the first call (``spend_blocked``), or when a call is refused on its way.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Final
from uuid import UUID

import structlog
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from src.core.config import settings
from src.core.constants import DOCUMENT_OCR_LLM_TYPE
from src.core.exceptions_domains import UsageLimitExceededError
from src.core.i18n import get_language_name, normalize_language
from src.core.prompt_store import read_prompt_file
from src.domains.document_ocr.pages import PageImage
from src.domains.usage_limits.enforcement import spend_blocked
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.invoke_helpers import invoke_with_instrumentation
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.output_truncation import is_output_truncated

logger = structlog.get_logger(__name__)

LLM_TYPE: Final = DOCUMENT_OCR_LLM_TYPE


@dataclass(frozen=True, slots=True)
class OcrOutcome:
    """What the slot read of a document's pages, and what it could not."""

    #: Page number (from 1) → its transcription.
    texts: dict[int, str] = field(default_factory=dict)
    #: Pages whose call failed (the provider raised): a later attempt may read them.
    failed: tuple[int, ...] = ()
    #: Pages whose answer was cut at the output budget or empty: read again, they would be again.
    refused: tuple[int, ...] = ()
    #: A spend ceiling stood in the way: what was not read was never asked.
    skipped_quota: bool = False

    def text(self) -> str:
        """The transcriptions in page order, a blank line between pages."""
        return "\n\n".join(self.texts[number] for number in sorted(self.texts))


@lru_cache(maxsize=1)
def _prompt() -> str:
    return read_prompt_file("document_ocr_prompt")


def _message(page: PageImage, language: str) -> HumanMessage:
    prompt = _prompt().format(language_name=get_language_name(normalize_language(language)))
    encoded = base64.b64encode(page.png).decode("ascii")
    return HumanMessage(
        content=[
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}},
        ]
    )


@dataclass(slots=True)
class _Reading:
    texts: dict[int, str] = field(default_factory=dict)
    failed: list[int] = field(default_factory=list)
    refused: list[int] = field(default_factory=list)
    skipped_quota: bool = False


async def transcribe_pages(
    pages: Sequence[PageImage],
    *,
    user_id: UUID | None,
    language: str,
    config: RunnableConfig | None,
) -> OcrOutcome:
    """Have the ``document_ocr`` slot transcribe each page.

    Args:
        pages: The pictures to read, already bounded.
        user_id: The account the reading is billed to; both ceilings see it.
        language: The reader's language: what a page with no text is described in.
        config: The caller's ``RunnableConfig``: the tracker its euros reach.

    Returns:
        The transcriptions, the pages not read and why, and whether a ceiling stopped the reading.
    """
    if not pages:
        return OcrOutcome()
    if await spend_blocked(user_id):
        return OcrOutcome(skipped_quota=True)
    llm = get_llm(LLM_TYPE)
    gate = asyncio.Semaphore(settings.document_ocr_concurrency)
    reading = _Reading()

    async def read(page: PageImage) -> None:
        async with gate:
            if reading.skipped_quota:
                return
            try:
                response = await invoke_with_instrumentation(
                    llm,
                    LLM_TYPE,
                    messages=[_message(page, language)],
                    config=config,
                    user_id=str(user_id) if user_id else None,
                )
            except UsageLimitExceededError:
                reading.skipped_quota = True
                return
            except Exception as failure:  # noqa: BLE001 — one page's failure is said, never fatal
                logger.warning("document_ocr_page_failed", error_type=type(failure).__name__)
                reading.failed.append(page.number)
                return
            text = coerce_content_to_text(response.content)
            if is_output_truncated(response) or not text.strip():
                reading.refused.append(page.number)
                return
            reading.texts[page.number] = text.strip()

    async with asyncio.TaskGroup() as group:
        for page in pages:
            group.create_task(read(page))
    logger.info(
        "document_ocr_read",
        pages=len(pages),
        read=len(reading.texts),
        failed=len(reading.failed),
        refused=len(reading.refused),
        skipped_quota=reading.skipped_quota,
    )
    return OcrOutcome(
        texts=reading.texts,
        failed=tuple(sorted(reading.failed)),
        refused=tuple(sorted(reading.refused)),
        skipped_quota=reading.skipped_quota,
    )


__all__ = ["LLM_TYPE", "OcrOutcome", "transcribe_pages"]
