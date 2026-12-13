"""What the exchange history gives back to a turn (ADR-417).

A turn computes one vector for the person's message, to choose the memories and the
journal entries it reads. Kept beside their words (``keep_turn_vector``), it lets a
later turn find again the exchanges that resemble what the person now says
(``recall_exchanges``): what they said then, and what LIA answered in that turn. No
model is called by either: the vector is the one the turn already has.

What comes back is what was SAID — the weak memory of the four (ADR-416) — so every
exchange carries who said it and when, and its reader presents it as such. Left out by
construction:

- what the model already reads: the last turns the discussion on screen still shows;
- the turn's own message;
- a routine's instruction replayed by the scheduler, which was not said then;
- the same request issued again (a similarity at or above a measured ceiling): a
  routine asked once more wants a fresh answer, and the one it got last time is the
  stalest thing a turn could read beside the new one;
- the same words said several times, but for the latest time;
- the history of an account that switched it off: the switch is read where the rows
  are, as every reader of the history does.

The account's most recent embedded messages are ranked by one statement, read through
``ix_exchange_history_owner_written`` and no further than a bound: a vector is read whole
to be compared (measured: about 8 MiB and 5 ms per thousand), so a turn's read must not
grow with the history. An exact ranking over a bounded read — no approximate index,
which could not carry these predicates anyway. Older messages are left to the search.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.message_reads import visible_only
from src.domains.conversations.models import ConversationMessage
from src.domains.users.models import User

__all__ = ["RecalledExchange", "keep_turn_vector", "recall_exchanges"]


@dataclass(frozen=True, slots=True)
class RecalledExchange:
    """An earlier exchange: what the person said, and what LIA answered in that turn.

    Attributes:
        run_id: The turn it belongs to; None when the archive named none.
        said_at: When the person said it.
        words: What the person said, as typed.
        answered_at: When LIA answered; None when the history holds no answer of that
            turn.
        answer: LIA's answer, as words; None likewise.
        score: How close what the person said then is to what they say now (0.0-1.0).
    """

    run_id: str | None
    said_at: datetime
    words: str
    answered_at: datetime | None
    answer: str | None
    score: float


async def keep_turn_vector(
    db: AsyncSession, owner: UUID, run_id: str, vector: Sequence[float]
) -> bool:
    """Keep the vector a turn computed for the person's message beside their words.

    The vector is the turn's FIRST words of the person (what its question was), kept
    once: a vector already there is never replaced, and a routine's replayed
    instruction takes none — it is never recalled.

    Args:
        db: The session the statement runs on; the caller commits.
        owner: The account the turn belongs to.
        run_id: The turn.
        vector: The vector the turn computed for the person's message.

    Returns:
        Whether an exchange took it. False when the history holds no words of that
        turn (switched off, or not kept), or they already have their vector.
    """
    history = ExchangeRecord.__table__
    asked = (
        select(history.c.id)
        .where(
            history.c.user_id == owner,
            history.c.run_id == run_id,
            history.c.author == ExchangeAuthor.PERSON,
            history.c.automated.is_(False),
        )
        .order_by(history.c.written_at, history.c.id)
        .limit(1)
        .scalar_subquery()
    )
    kept = await db.execute(
        update(history)
        .where(history.c.id == asked, history.c.embedding.is_(None))
        .values(embedding=list(vector))
        .returning(history.c.id)
    )
    return kept.first() is not None


async def recall_exchanges(
    db: AsyncSession,
    owner: UUID,
    vector: Sequence[float],
    *,
    limit: int,
    min_score: float,
    excluding_run: str | None,
    current_discussion: UUID | None,
    turns_in_view: int,
    same_request_score: float,
    scan_max: int,
) -> list[RecalledExchange]:
    """The earlier exchanges closest to what the person says, the closest first.

    Args:
        db: A session; two reads, no transaction is kept.
        owner: The account — and no other's.
        vector: The vector of what the person says now.
        limit: The most exchanges returned; 0 reads nothing.
        min_score: The similarity an earlier message needs (0.0-1.0).
        same_request_score: The similarity from which an earlier message is the same
            request issued again, and is left out: it wants a fresh answer, not the
            one it got. Above 1.0 nothing is.
        excluding_run: The turn asking, whose own message is never recalled; None
            leaves no turn out.
        current_discussion: The discussion the turn runs in, or None when it runs in
            none: what the model still reads of it is left out.
        turns_in_view: How many of that discussion's last turns the model reads.
        scan_max: How many of the account's most recent messages are ranked: what
            bounds the read as a history grows. Older ones are left to the search.

    Returns:
        The exchanges, the closest first; none when the account's history is off.
    """
    if limit <= 0 or scan_max <= 0:
        return []
    # The messages a recall may rank, the most recent first and no further than the
    # bound: a vector is read whole to be compared, so the read must not grow with the
    # history. LIA's rows, words that carry no vector and replayed instructions are not
    # among them, and use none of the depth up.
    recent = (
        select(
            ExchangeRecord.id,
            ExchangeRecord.run_id,
            ExchangeRecord.words,
            ExchangeRecord.written_at,
            ExchangeRecord.conversation_id,
            ExchangeRecord.embedding,
        )
        .join(
            User,
            and_(User.id == ExchangeRecord.user_id, User.exchange_history_enabled.is_(True)),
        )
        .where(
            ExchangeRecord.user_id == owner,
            ExchangeRecord.author == ExchangeAuthor.PERSON,
            ExchangeRecord.automated.is_(False),
            ExchangeRecord.embedding.is_not(None),
        )
        .order_by(ExchangeRecord.written_at.desc(), ExchangeRecord.id.desc())
        .limit(scan_max)
        .subquery("recent")
    ).c
    score = 1 - recent.embedding.cosine_distance(list(vector))
    said = select(
        recent.id,
        recent.run_id,
        recent.words,
        recent.written_at,
        score.label("score"),
        # The same words said several times: the latest time stands for them all.
        func.row_number()
        .over(
            partition_by=func.lower(func.btrim(recent.words)),
            order_by=(recent.written_at.desc(), recent.id.desc()),
        )
        .label("nth"),
    )
    if excluding_run:
        said = said.where(recent.run_id.is_distinct_from(excluding_run))
    if current_discussion is not None:
        # The instants of the person's last visible messages there: from the oldest of
        # them on, the model reads the discussion itself.
        in_view = (
            visible_only(
                select(ConversationMessage.created_at).where(
                    ConversationMessage.conversation_id == current_discussion,
                    ConversationMessage.role == "user",
                ),
                include_hidden=False,
            )
            .order_by(ConversationMessage.created_at.desc(), ConversationMessage.id.desc())
            .limit(turns_in_view)
            .subquery()
        )
        view_starts = select(func.min(in_view.c.created_at)).scalar_subquery()
        said = said.where(
            or_(
                recent.conversation_id != current_discussion,
                view_starts.is_(None),
                recent.written_at < view_starts,
            )
        )
    ranked = said.subquery()
    closest = (
        await db.execute(
            select(ranked.c.run_id, ranked.c.words, ranked.c.written_at, ranked.c.score)
            .where(
                ranked.c.nth == 1,
                ranked.c.score >= min_score,
                ranked.c.score < same_request_score,
            )
            # At an equal closeness the latest comes first; the identifier ends the order.
            .order_by(ranked.c.score.desc(), ranked.c.written_at.desc(), ranked.c.id.desc())
            .limit(limit)
        )
    ).all()
    turns = [row.run_id for row in closest if row.run_id is not None]
    answers: dict[str, tuple[str, datetime]] = {}
    if turns:
        answered = await db.execute(
            select(ExchangeRecord.run_id, ExchangeRecord.words, ExchangeRecord.written_at)
            .where(
                ExchangeRecord.user_id == owner,
                ExchangeRecord.author == ExchangeAuthor.LIA,
                ExchangeRecord.run_id.in_(turns),
            )
            .order_by(ExchangeRecord.written_at, ExchangeRecord.id)
        )
        # Read in the order it was said: the last answer of a turn is the one kept.
        answers = {row.run_id: (row.words, row.written_at) for row in answered}
    return [
        RecalledExchange(
            run_id=row.run_id,
            said_at=row.written_at,
            words=row.words,
            answered_at=answers[row.run_id][1] if row.run_id in answers else None,
            answer=answers[row.run_id][0] if row.run_id in answers else None,
            score=float(row.score),
        )
        for row in closest
    ]
