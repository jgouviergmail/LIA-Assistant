"""A passing fact fades once nothing recalled it for its owner's count of days (ADR-415).

A memory has two lifetimes. A lasting one (pinned, or a directive) never fades. A
passing fact — unpinned, no directive — fades when nothing recalled it for the number
of days ITS account chose (``users.memory_passing_retention_days``), counted from its
last recall, or from its creation when it was never recalled.

Fading goes through the supersession trail (ADR-235): the fact leaves the active set
(``invalidated_at``) with the mark ``forgotten``, and its owner restores it while the
trail keeps it. Nothing is deleted here.

One rule, two readers that must agree: the day the screen shows (``fades_at``) and the
nightly statement (``forget_passing_facts``). Both count ELAPSED time on absolute
instants (ADR-318), read on the application's clock, the one that stamped
``created_at`` and ``last_accessed_at``. Both stand still for an account whose memory
is off: nothing could recall a fact there, so nothing fades and no day is announced
(``fading_days_of``, ``fading_days``).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import DateTime, Interval, and_, func, literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from sqlalchemy.sql.elements import ColumnElement

from src.domains.memories.models import Memory, MemoryCategory
from src.domains.memories.protection import is_directive
from src.domains.users.models import User

__all__ = [
    "fades_at",
    "fading_days",
    "fading_days_of",
    "forget_passing_facts",
    "list_forgotten",
    "restart_passing_counts",
    "restore_forgotten",
    "set_passing_retention_days",
]

#: A day counted as elapsed hours: ``timestamptz + N days`` follows the session's
#: zone across a clock change, ``+ N × 24 hours`` never does.
_HOURS_A_DAY = 24


def fading_days_of(account: User) -> int | None:
    """The count of days an account's passing facts fade by, as things stand.

    Args:
        account: The account.

    Returns:
        Its own count, or None while its memory is off: nothing fades for it then.
    """
    return account.memory_passing_retention_days if account.memory_enabled else None


def fades_at(memory: Memory, days: int | None) -> datetime | None:
    """The instant a memory fades unless something recalls it before.

    Args:
        memory: The memory.
        days: The count its owner's facts fade by (``fading_days_of``); None while
            nothing fades for that account.

    Returns:
        The instant, or None for a memory that lasts (pinned, or a directive), for one
        that already left the active set, and while nothing fades for its owner.
    """
    if days is None:
        return None
    if memory.pinned or is_directive(memory.category) or memory.invalidated_at is not None:
        return None
    return (memory.last_accessed_at or memory.created_at) + timedelta(days=days)


def _passing() -> ColumnElement[bool]:
    """The rows that can fade: active, unpinned, no directive."""
    return and_(
        Memory.invalidated_at.is_(None),
        Memory.pinned.is_(False),
        Memory.category != MemoryCategory.PROCEDURAL.value,
    )


def _faded() -> ColumnElement[bool]:
    """The rows the trail holds because they faded, not because a correction retired them."""
    return and_(Memory.forgotten.is_(True), Memory.invalidated_at.is_not(None))


async def forget_passing_facts(db: AsyncSession) -> list[tuple[UUID, str]]:
    """Fade every passing fact past its owner's count of days, in one statement.

    Deciding and writing are one statement, so no selection goes stale between a read
    and a write: a pin or a recall committed while the statement waits on that row is
    read again before the row is written. Nothing fades for an account whose memory
    is off, where nothing could have recalled it.

    Args:
        db: The session the statement runs on; the caller commits.

    Returns:
        ``(account, category)`` of each fact that faded.
    """
    now = datetime.now(UTC)
    count_of_days = func.make_interval(
        0, 0, 0, 0, User.memory_passing_retention_days * _HOURS_A_DAY, type_=Interval()
    )
    counted_from = func.coalesce(Memory.last_accessed_at, Memory.created_at)
    statement = (
        update(Memory)
        .where(
            Memory.user_id == User.id,
            User.memory_enabled.is_(True),
            _passing(),
            # Bound once, typed: the comparison has no column to take a type from.
            counted_from + count_of_days < literal(now, DateTime(timezone=True)),
        )
        .values(invalidated_at=now, forgotten=True)
        .returning(Memory.user_id, Memory.category)
        .execution_options(synchronize_session=False)
    )
    rows = (await db.execute(statement)).all()
    return [(row.user_id, row.category) for row in rows]


async def fading_days(db: AsyncSession, owner: UUID) -> int | None:
    """``fading_days_of`` for a reader that holds no account row.

    Args:
        db: The session to read with.
        owner: The account.

    Returns:
        The account's own count, or None while its memory is off.

    Raises:
        NoResultFound: When the account does not exist; no count is guessed for it.
    """
    days, memory_is_on = (
        await db.execute(
            select(User.memory_passing_retention_days, User.memory_enabled).where(User.id == owner)
        )
    ).one()
    return int(days) if memory_is_on else None


async def set_passing_retention_days(db: AsyncSession, owner: UUID, days: int) -> None:
    """Write an account's own count of days.

    The next nightly statement reads it: a shorter count fades the facts it leaves
    behind that night, each restorable while the trail keeps it.

    Args:
        db: The session the statement runs on; the caller commits.
        owner: The account.
        days: The count, already held to its bounds by the write schema (the column's
            CHECK refuses anything else).
    """
    # Synchronized with the session: an account row it already holds reads the new
    # count at once, so every projection of the same session dates with it.
    await db.execute(
        update(User).where(User.id == owner).values(memory_passing_retention_days=days)
    )


async def restart_passing_counts(db: AsyncSession, owner: UUID) -> int:
    """Start the count of every passing fact of an account again, from now.

    For the person switching memory back on: nothing could recall a fact while it was
    off, so the days it spent there are not held against it.

    Args:
        db: The session the statement runs on; the caller commits.
        owner: The account.

    Returns:
        How many facts start a fresh count.
    """
    statement = (
        update(Memory)
        .where(Memory.user_id == owner, _passing())
        .values(last_accessed_at=datetime.now(UTC))
        .returning(Memory.id)
        .execution_options(synchronize_session=False)
    )
    return len((await db.execute(statement)).all())


async def list_forgotten(db: AsyncSession, owner: UUID, *, limit: int) -> tuple[list[Memory], int]:
    """An account's faded facts, the most recently faded first, with their exact total.

    One filtered statement answers the page and the total (ADR-185); the vectors stay
    in the database.

    Args:
        db: The session to read with.
        owner: The account.
        limit: Most rows returned.

    Returns:
        ``(page, total)``: the page, and how many faded facts the trail holds in all.
    """
    statement = (
        select(Memory, func.count().over().label("faded_total"))
        .where(Memory.user_id == owner, _faded())
        .order_by(Memory.invalidated_at.desc(), Memory.id.desc())
        .limit(limit)
        .options(
            defer(Memory.embedding, raiseload=True),
            defer(Memory.keyword_embedding, raiseload=True),
        )
    )
    rows = (await db.execute(statement)).all()
    if not rows:
        return [], 0
    return [row[0] for row in rows], int(rows[0].faded_total)


async def restore_forgotten(db: AsyncSession, owner: UUID, memory_id: UUID) -> Memory | None:
    """Bring a faded fact back to the active set, with a fresh count of days.

    It is compared again by the consolidation: what was learned while it was away may
    say the same thing.

    Args:
        db: The session the statement runs on; the caller commits.
        owner: The account asking.
        memory_id: The fact to restore.

    Returns:
        The restored memory, or None when the account holds no faded fact of that
        identifier (unknown, another account's, active, or retired by a correction).
    """
    statement = (
        update(Memory)
        .where(Memory.id == memory_id, Memory.user_id == owner, _faded())
        .values(
            invalidated_at=None,
            forgotten=False,
            last_accessed_at=datetime.now(UTC),
            consolidation_checked_at=None,
        )
        .returning(Memory)
        .execution_options(synchronize_session=False, populate_existing=True)
    )
    restored: Memory | None = await db.scalar(statement)
    return restored
