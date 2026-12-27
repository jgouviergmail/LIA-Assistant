"""A period of the exchange history, read in a block (ADR-416 amendment 2026-12-10).

The journal's consolidation steps back from what was said over the last days: it reads
the period as ONE block, where a turn reads a few exchanges that resemble its message
(``exchange_recall``) and the person reads their list (``exchange_listing``). The
history outlives a reset and a deletion, so the block holds what the archive of the
discussions no longer does.

What a period carries:

- the exchanges said since an instant — and no later than another, when the reader
  names the instant it reads at — in the order they were said, each with who said it,
  when, where (a discussion's own exchanges read as one dialogue) and what LIA said on
  its own (``kind``);
- the turns a routine replayed are LEFT OUT, the instruction and the answer its run
  gave: an automatism is no behaviour of the person's. They are counted, exactly;
- at most ``limit`` exchanges, the NEWEST, with the period's exact size beside them
  (ADR-185): a bound that is reached is stated, never silent;
- a long text by its beginning, with the fact that it was cut.

The history of an account that switched it off is not read: ``None``, which a caller
tells apart from a period in which nothing was said.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.domains.conversations.exchange_history import exchange_history_enabled
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord

__all__ = ["ExchangePeriod", "SaidInPeriod", "read_period", "said_since"]


@dataclass(frozen=True, slots=True)
class SaidInPeriod:
    """One exchange of a period.

    Attributes:
        exchange_id: Its row in the history.
        conversation_id: The discussion it was said in (which may be gone since).
        author: Who said it.
        kind: The archive's name for what LIA said on its own; None for a turn's message.
        written_at: When it was said (UTC).
        words: What was said — its beginning when it is long.
        cut: Whether the text goes on after ``words``.
    """

    exchange_id: UUID
    conversation_id: UUID
    author: ExchangeAuthor
    kind: str | None
    written_at: datetime
    words: str
    cut: bool


@dataclass(frozen=True, slots=True)
class ExchangePeriod:
    """What an account's history holds of a period.

    Attributes:
        items: The exchanges read, in the order they were said: the newest ``limit``.
        total: The exact number of exchanges the period holds, routine turns apart.
        replayed: The exact number of exchanges left out as a routine's turn.
    """

    items: list[SaidInPeriod]
    total: int
    replayed: int


def _in_period(
    owner: UUID, since: datetime | None, until: datetime | None = None
) -> ColumnElement[bool]:
    """The account's exchanges said after ``since`` and no later than ``until``.

    A bound that is None bounds nothing: every exchange before, or every one after.
    """
    bounds = [ExchangeRecord.user_id == owner]
    if since is not None:
        bounds.append(ExchangeRecord.written_at > since)
    if until is not None:
        bounds.append(ExchangeRecord.written_at <= until)
    return and_(*bounds)


def _replayed(
    owner: UUID, since: datetime | None, until: datetime | None = None
) -> ColumnElement[bool]:
    """An exchange of a routine's turn: the replayed instruction, or its run's answer.

    A turn with no run named joins nothing: ``NULL IN (…)`` would be unknown, and an
    unknown row is neither read nor counted, so the run is tested for first.
    """
    # Its own reading of the table: the runs are the period's, whatever row is tested.
    replay = aliased(ExchangeRecord)
    bounds = [replay.user_id == owner]
    if since is not None:
        bounds.append(replay.written_at > since)
    if until is not None:
        bounds.append(replay.written_at <= until)
    routine_runs = select(replay.run_id).where(
        and_(*bounds),
        replay.automated.is_(True),
        replay.run_id.is_not(None),
    )
    return or_(
        ExchangeRecord.automated.is_(True),
        and_(ExchangeRecord.run_id.is_not(None), ExchangeRecord.run_id.in_(routine_runs)),
    )


async def said_since(db: AsyncSession, owner: UUID, *, since: datetime | None) -> bool:
    """Whether the history holds an exchange a period starting at ``since`` would read.

    New matter for an analysis: something the person or LIA said, never a routine's
    turn alone — an automatism that ran is nothing to step back from.

    Args:
        db: A session; one read.
        owner: The account.
        since: The instant the period starts after; None for the whole history.

    Returns:
        True when there is one; False when there is none or the history is switched off.
    """
    if not await exchange_history_enabled(db, owner):
        return False
    return bool(
        await db.scalar(
            select(
                select(ExchangeRecord.id)
                .where(_in_period(owner, since), ~_replayed(owner, since))
                .exists()
            )
        )
    )


async def read_period(
    db: AsyncSession,
    owner: UUID,
    *,
    since: datetime,
    limit: int,
    words_max_chars: int,
    until: datetime | None = None,
) -> ExchangePeriod | None:
    """Read what an account's history holds since an instant, as one block.

    The page and its two counts come from ONE statement (ADR-185): one snapshot, so an
    exchange written meanwhile can never be in the page and missing from the total. The
    counts are one aggregate row, always present; the page joins it, so an empty page
    still carries them.

    Args:
        db: A session; the switch, then one statement.
        owner: The account — and no other's.
        since: The instant the period starts after.
        limit: The most exchanges read; the newest are kept.
        words_max_chars: The most characters read of one text.
        until: The instant the period ends at, itself included; None reads up to now.
            A reader that marks what it read by an instant names it here, so that what
            is said meanwhile belongs to its next read, whole, and to no other.

    Returns:
        The period, or None when the account does not keep what is said.
    """
    if not await exchange_history_enabled(db, owner):
        return None
    in_period = _in_period(owner, since, until)
    replayed = _replayed(owner, since, until)
    counts = (
        select(
            func.count().filter(~replayed).label("total"),
            func.count().filter(replayed).label("replayed"),
        )
        .where(in_period)
        .cte("period_counts")
    )
    page = (
        select(
            ExchangeRecord.id,
            ExchangeRecord.conversation_id,
            ExchangeRecord.author,
            ExchangeRecord.kind,
            ExchangeRecord.written_at,
            func.left(ExchangeRecord.words, words_max_chars).label("words"),
            (func.char_length(ExchangeRecord.words) > words_max_chars).label("cut"),
        )
        .where(in_period, ~replayed)
        .order_by(ExchangeRecord.written_at.desc(), ExchangeRecord.id.desc())
        .limit(limit)
        .cte("period_page")
    )
    rows = (
        await db.execute(
            select(counts.c.total, counts.c.replayed, page)
            .select_from(counts.outerjoin(page, true()))
            .order_by(page.c.written_at.desc(), page.c.id.desc())
        )
    ).all()
    return ExchangePeriod(
        items=[
            SaidInPeriod(
                exchange_id=row.id,
                conversation_id=row.conversation_id,
                author=row.author,
                kind=row.kind,
                written_at=row.written_at,
                words=row.words,
                cut=bool(row.cut),
            )
            for row in reversed(rows)
            if row.id is not None
        ],
        total=int(rows[0].total),
        replayed=int(rows[0].replayed),
    )
