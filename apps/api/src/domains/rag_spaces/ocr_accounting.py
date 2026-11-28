"""What an out-of-turn reading pays for OCR, and where it is said (owner request 2026-11-26).

A reading outside a turn (a knowledge space indexing a document, a document attached to a message
being uploaded) has no turn's tracker to see the model calls OCR makes. :func:`billed_reading`
opens the accounting around the reading door (``document_reading``):

- a capture on the reading's config, billed through the out-of-turn funnel
  (``bill_captured_usage``): ``token_usage_logs``, the run's summary and the account's statistics
  (tokens and euros, under the ``document_ocr`` slot), and one row in the decision register, routed
  by the caller's task type, its ``source`` the caller's (``user`` for what the person added,
  ``scheduled`` for what a source the person set up brought in). A reading that fails or is
  cancelled after a paid call is billed all the same, filed ``failed``;
- the figures the caller shows beside its record: tokens and euros.

A reading that read no picture spent nothing and files nothing. No consultation is filed: the
document is already in hand (the person's upload, or a file whose source read was filed by its own
surface), and OCR opens no source of the person's (``NOT_A_READER`` in
``effects/user_data_readers``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Literal, TypedDict
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from sqlalchemy import select

from src.core.config import settings
from src.core.constants import DOCUMENT_OCR_LLM_TYPE
from src.core.i18n import resolve_language
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.rag_spaces.document_reading import DocumentReading, OcrBilling
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.token_capture import TokenCaptureHandler, captured_usage
from src.infrastructure.proactive.tracking import (
    bill_captured_usage,
    capture_spend_on_failure,
    generate_proactive_run_id,
)


@dataclass(frozen=True, slots=True)
class OcrSpend:
    """What reading a document's pictures cost: zero when no picture was read."""

    tokens: int = 0
    cost_eur: float = 0.0


@dataclass(frozen=True, slots=True)
class OutOfTurnOcr:
    """Who pays for an out-of-turn reading, under which route, and how much it sends."""

    #: The account billed, and whose language a picture holding no text is described in.
    owner: UUID
    #: The out-of-turn funnel's task type: the decision register's route.
    task_type: str
    #: What was read (a document's id), the run's target.
    target_id: str
    #: Who asked: the person (``user``), or a source they set up (``scheduled``).
    source: Literal["user", "scheduled"]
    #: Pages of pictures one reading sends to OCR.
    page_limit: int
    #: Past the limit: read the first pages and state the rest, or refuse whole.
    cut_past_limit: bool = False


class _Bill(TypedDict):
    """What the reading's capture is billed under, on success as on failure."""

    user_id: UUID
    task_type: str
    target_id: str
    model_name: str
    source: str
    run_id: str
    llm_type: str


def slot_model() -> str:
    """The model the ``document_ocr`` slot resolves to, the price the capture falls back to."""
    return str(get_llm_config_for_agent(settings, DOCUMENT_OCR_LLM_TYPE).model)


async def _language_of(user_id: UUID) -> str:
    """The account's language: what a page holding no text is described in."""
    async with get_db_context() as db:
        stored = await db.scalar(select(User.language).where(User.id == user_id))
    return resolve_language(stored)


async def billed_reading(
    request: OutOfTurnOcr, read: Callable[[OcrBilling], Awaitable[DocumentReading]]
) -> tuple[DocumentReading, OcrSpend]:
    """Run a reading through the door, its OCR billed to the account and filed in the register.

    Args:
        request: Who pays, under which route, and how much one reading sends.
        read: The reading, handed the billing it must pass to the door.

    Returns:
        The reading, and what its OCR cost.

    Raises:
        Exception: Whatever the reading raises, after its paid calls were billed ``failed``.
    """
    model = slot_model()
    capture = TokenCaptureHandler(model)
    bill = _Bill(
        user_id=request.owner,
        task_type=request.task_type,
        target_id=request.target_id,
        model_name=model,
        source=request.source,
        run_id=generate_proactive_run_id(request.task_type, request.target_id),
        llm_type=DOCUMENT_OCR_LLM_TYPE,
    )
    billing = OcrBilling(
        user_id=request.owner,
        config=RunnableConfig(callbacks=[capture]),
        language=partial(_language_of, request.owner),
        page_limit=request.page_limit,
        cut_past_limit=request.cut_past_limit,
    )
    async with capture_spend_on_failure(capture, **bill):
        reading = await read(billing)
    spend = OcrSpend()
    if capture.has_usage:
        usage = captured_usage(capture, model)
        spend = OcrSpend(
            tokens=usage.tokens_in + usage.tokens_out + usage.tokens_cache,
            cost_eur=round(usage.cost_eur, 6),
        )
    await bill_captured_usage(capture, failed=reading.refusal is not None, **bill)
    return reading, spend


__all__ = ["OcrSpend", "OutOfTurnOcr", "billed_reading", "slot_model"]
