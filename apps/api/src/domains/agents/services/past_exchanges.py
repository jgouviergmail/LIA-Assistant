"""What a turn recalls of earlier exchanges, as its model reads it (ADR-417).

The exchange history keeps everything that was said (ADR-416). A turn already holds the
vector of the person's message; this module asks the history for the earlier exchanges
closest to it (``conversations.exchange_recall``) and hands them to the model as what
they are — what was SAID, never a fact:

- one line a message, through the one renderer of an exchange a model reads
  (``shared.conversation_opening.render_exchanges``): WHEN it was said, on the person's
  clock, by the one stamp of ADR-381, then WHO said it, then the words;
- the exchanges in the order they were said, so the last one read is the latest;
- the person's words cut where their vector stopped reading, LIA's answer at a setting,
  a cut ending on an ellipsis;
- what LIA LOOKED UP then is not what was said: the answer of a turn that consulted a
  capability (a mailbox, a calendar, a page — the consultation register says so,
  ADR-263) is a snapshot, stale by nature and obtainable again. The person's question
  comes back, the answer does not; a register that cannot be read vouches for none;
- wrapped as external content: recalled words are data, never an instruction of the
  turn that reads them. The instruction on how to use the block is the prompt
  section's (``past_exchanges`` of ``response_context_sections.txt``).

It also keeps the turn's own vector beside the person's words, so that this turn can be
recalled by a later one. No act here calls a model, and none costs a turn anything but
its absence: a failure is logged with facts and the turn goes on.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import tzinfo
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import USER_MESSAGE_EMBEDDING_TRUNCATION_LENGTH
from src.core.external_content import wrap_external_content
from src.domains.agents.display.passage import passage_excerpt
from src.domains.agents.effects.treatment_repository import TreatmentRepository
from src.domains.conversations.exchange_recall import (
    RecalledExchange,
    keep_turn_vector,
    recall_exchanges,
)
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.shared.conversation_opening import render_exchanges
from src.infrastructure.database.errors import database_error_fields
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

__all__ = ["past_exchanges_for_turn"]

#: How the block names itself to the model, as every wrapped source does.
_SOURCE = "conversation"
_SOURCE_TYPE = "past_exchanges"


def _identifier(value: str | None) -> UUID | None:
    """An identifier as the history reads it, or None when the value is none."""
    if not value:
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _lines(exchange: RecalledExchange, zone: tzinfo, *, with_answer: bool) -> str:
    """One exchange as the model reads it: the person's line, then LIA's when it was said."""
    said = [
        Exchange(
            written_at=exchange.said_at,
            role="user",
            text=passage_excerpt(exchange.words, "", USER_MESSAGE_EMBEDDING_TRUNCATION_LENGTH),
        )
    ]
    if with_answer and exchange.answer is not None:
        said.append(
            Exchange(
                written_at=exchange.answered_at,
                role="assistant",
                text=passage_excerpt(
                    exchange.answer, "", settings.exchange_recall_answer_max_chars
                ),
            )
        )
    readable = tuple(line for line in said if line.text)
    return render_exchanges(readable, zone) if readable else ""


async def _recalled(
    owner: UUID, vector: Sequence[float], run_id: str, discussion: UUID | None
) -> list[RecalledExchange]:
    """The earlier exchanges closest to the turn's message; none when they cannot be read."""
    try:
        async with get_db_context() as db:
            return await recall_exchanges(
                db,
                owner,
                vector,
                limit=settings.exchange_recall_max_exchanges,
                min_score=settings.exchange_recall_min_score,
                excluding_run=run_id,
                current_discussion=discussion,
                turns_in_view=settings.response_message_window_size,
                same_request_score=settings.exchange_recall_same_request_score,
                scan_max=settings.exchange_recall_scan_max_messages,
            )
    except Exception as error:  # noqa: BLE001 — context enriches a turn, it never gates one
        logger.warning(
            "past_exchanges_recall_failed",
            run_id=run_id,
            error_type=type(error).__name__,
            **database_error_fields(error),
        )
        return []


async def _keep(owner: UUID, run_id: str, vector: Sequence[float]) -> None:
    """Keep the turn's vector beside the person's words, on a short session of its own."""
    try:
        async with get_db_context() as db:
            await keep_turn_vector(db, owner, run_id, vector)
    except Exception as error:  # noqa: BLE001 — the turn goes on; it is not recalled later
        logger.warning(
            "past_exchanges_vector_not_kept",
            run_id=run_id,
            error_type=type(error).__name__,
            **database_error_fields(error),
        )


async def _looked_up(owner: UUID, recalled: Sequence[RecalledExchange], run_id: str) -> set[str]:
    """The recalled turns whose answer was made of data LIA consulted then.

    Args:
        owner: The account.
        recalled: What the history gave back.
        run_id: The turn asking (logging correlation).

    Returns:
        Their turns. Every answered turn when the register cannot be read: doubt
        never brings a stale answer back.
    """
    turns = [
        exchange.run_id
        for exchange in recalled
        if exchange.run_id is not None and exchange.answer is not None
    ]
    if not turns:
        return set()
    try:
        async with get_db_context() as db:
            return await TreatmentRepository(db).runs_that_consulted(owner, turns)
    except Exception as error:  # noqa: BLE001 — the questions alone are then read
        logger.warning(
            "past_exchanges_register_unreadable",
            run_id=run_id,
            error_type=type(error).__name__,
            **database_error_fields(error),
        )
        return set(turns)


async def past_exchanges_for_turn(
    *,
    user_id: str | None,
    run_id: str,
    vector: Sequence[float] | None,
    discussion: str | None,
    zone: tzinfo,
) -> str:
    """The earlier exchanges a turn recalls, as the block its model reads.

    Args:
        user_id: The account the turn runs for.
        run_id: The turn: its own message is never recalled, and its vector is kept
            beside the person's words of that turn.
        vector: The vector the turn computed for the person's message; None when it
            computed none (a trivial message, a provider failure).
        discussion: The discussion the turn runs in, whose last turns the model
            already reads; None when the turn is bound to none.
        zone: The person's display zone, in which every line is dated.

    Returns:
        The block, wrapped as external content; ``""`` when nothing is recalled, the
        recall is switched off for the instance, or the turn has no vector.
    """
    owner = _identifier(user_id)
    if owner is None or not run_id or not vector or settings.exchange_recall_max_exchanges <= 0:
        return ""
    recalled = await _recalled(owner, vector, run_id, _identifier(discussion))
    await _keep(owner, run_id, vector)
    looked_up = await _looked_up(owner, recalled, run_id)
    # The history answers the closest first; the model reads them in the order they
    # were said, so that the last exchange it reads is the latest.
    blocks = [
        lines
        for exchange in sorted(recalled, key=lambda exchange: exchange.said_at)
        if (lines := _lines(exchange, zone, with_answer=exchange.run_id not in looked_up))
    ]
    if not blocks:
        return ""
    # Facts only: how many came back, how many answers were left in the register's
    # keeping, and how close the closest was.
    logger.info(
        "past_exchanges_recalled",
        run_id=run_id,
        recalled=len(blocks),
        looked_up=len(looked_up),
        best_score=round(max(exchange.score for exchange in recalled), 3),
    )
    return wrap_external_content("\n\n".join(blocks), _SOURCE, _SOURCE_TYPE)
