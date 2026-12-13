"""What was said, kept beyond the discussion it was said in (ADR-416).

The weak memory of the four: everything said in a discussion, by the person and by LIA,
dated with its author. It is kept when its discussion is reset or deleted, and erased by
its age alone — the account's own count of days — or by the person. Nothing in it is a
fact: either of them may have been wrong, so a reader presents it as « what was said ».

One door writes it. ``record_exchange`` is called by the one door that archives a
message (``ConversationService.archive_message``), in that archive's own transaction and
behind a savepoint: the history never costs the archive its message.

« Everything that was said » is decided on what the archive DECLARES of a row, never on
its words: a visible row the person or LIA wrote, except a notice of the instance's
administration, which whoever archives it declares (the history reads no notification
registry, so it depends on none). The person's words are kept as typed; an HTML answer
is kept as its text, through the one door that turns an answer into Markdown.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Interval, delete, func, literal, select, update
from sqlalchemy.dialects.postgresql import Insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import CONVERSATION_RUN_ID_MAX_LENGTH, EXCHANGE_HISTORY_KIND_MAX_CHARS
from src.core.field_names import FIELD_IS_AUTOMATED_SOURCE, FIELD_RUN_ID
from src.core.html_markdown import html_to_markdown, is_html_document
from src.domains.conversations.exchange_history_models import (
    AUTHOR_BY_ROLE,
    ExchangeAuthor,
    ExchangeRecord,
)
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.users.models import User
from src.infrastructure.database.errors import database_error_fields
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

__all__ = [
    "ArchivedExchange",
    "ExchangeAuthor",
    "ExchangeHistoryState",
    "erase_exchanges",
    "exchange_history_enabled",
    "exchange_history_state",
    "exchange_of",
    "purge_aged_exchanges",
    "record_exchange",
    "set_exchange_history",
    "words_of",
]

#: The key under which the archive names a row's nature (``proactive_heartbeat``…).
_KIND_KEY = "type"
#: A day counted as elapsed hours: ``timestamptz - N days`` follows the session's zone
#: across a clock change, ``- N × 24 hours`` never does (ADR-318).
_HOURS_A_DAY = 24


@dataclass(frozen=True, slots=True)
class ArchivedExchange:
    """What the archive declares of a row that is an exchange.

    Attributes:
        author: Who said it.
        kind: The archive's own name for the row's nature, None for a turn's message.
        automated: A routine's instruction replayed by the scheduler, not words typed then.
        run_id: The turn it belongs to, None when the archive names none.
    """

    author: ExchangeAuthor
    kind: str | None
    automated: bool
    run_id: str | None


def exchange_of(
    role: str,
    metadata: Mapping[str, object] | None,
    *,
    hidden: bool,
    administration_notice: bool,
) -> ArchivedExchange | None:
    """Read an archived row as an exchange, or say it is none.

    Args:
        role: The archive's role of the row.
        metadata: What the archive stamped on it.
        hidden: Whether the row belongs to an out-of-turn run (never shown in the chat).
        administration_notice: Whether its archiver declared it a notice of the
            instance's administration (an incident report, a contract that moved).

    Returns:
        The exchange; None for a hidden row (a run's brief), a row neither the person
        nor LIA wrote, and a notice of the instance's administration.
    """
    author = AUTHOR_BY_ROLE.get(role)
    if author is None or hidden or administration_notice:
        return None
    stamped = metadata or {}
    named = stamped.get(_KIND_KEY)
    kind = named[:EXCHANGE_HISTORY_KIND_MAX_CHARS] if isinstance(named, str) and named else None
    run = stamped.get(FIELD_RUN_ID)
    return ArchivedExchange(
        author=author,
        kind=kind,
        # A mark the archive wrote as a boolean, never the truthiness of a value.
        automated=stamped.get(FIELD_IS_AUTOMATED_SOURCE) is True,
        # An identifier is whole or absent: a cut one would join the wrong turn.
        run_id=(
            run if isinstance(run, str) and 0 < len(run) <= CONVERSATION_RUN_ID_MAX_LENGTH else None
        ),
    )


async def words_of(author: ExchangeAuthor, content: str) -> str:
    """What was said, as words.

    Args:
        author: Who said it.
        content: The message as archived.

    Returns:
        The person's words as typed; an answer as Markdown, an HTML document converted
        through the one door that reads an answer (ADR-291).
    """
    if author is ExchangeAuthor.PERSON or not is_html_document(content):
        return content
    # Converting a card is CPU work (measured 2026-12-10: up to 108 ms for 68 KB), so it
    # runs off the event loop every open stream shares.
    return await asyncio.to_thread(html_to_markdown, content)


async def record_exchange(
    db: AsyncSession, message: ConversationMessage, *, administration_notice: bool
) -> None:
    """Keep an archived message's words in its owner's exchange history.

    Runs in the archive's transaction, behind a savepoint: whatever goes wrong here is
    said in a log line and leaves the archive whole. One statement decides and writes,
    so the account's switch is read where the row is written; a message is kept once.

    Args:
        db: The archive's session; the caller commits.
        message: The row the archive just created.
        administration_notice: Whether its archiver declared it a notice of the
            instance's administration, which is no exchange.
    """
    said = exchange_of(
        message.role,
        message.message_metadata,
        hidden=message.hidden,
        administration_notice=administration_notice,
    )
    if said is None:
        return
    try:
        words = await words_of(said.author, message.content)
    except Exception as error:
        _say_it_was_not_kept(message, said, error)
        return
    if not words.strip():
        return
    # What the archive's transaction had pending is flushed here, before the savepoint
    # and outside what this door forgives: a failure of it is the archive's own, never
    # said as the history's, and a rolled-back savepoint undoes nothing but this write.
    await db.flush()
    try:
        async with db.begin_nested():
            await db.execute(_keep(message, said, words))
    except Exception as error:
        _say_it_was_not_kept(message, said, error)


def _say_it_was_not_kept(
    message: ConversationMessage, said: ArchivedExchange, error: Exception
) -> None:
    """Say, with facts alone, that an exchange was left out of the history.

    The weak memory never costs the archive its message: the failure is said, then left
    behind. No word of the message and no text of the error is logged (ADR-317).
    """
    logger.error(
        "exchange_history_write_failed",
        message_id=str(message.id),
        author=said.author.value,
        error_type=type(error).__name__,
        **database_error_fields(error),
    )


def _keep(message: ConversationMessage, said: ArchivedExchange, words: str) -> Insert:
    """The statement keeping one exchange, for an account whose history is on."""
    history = ExchangeRecord.__table__
    now = datetime.now(UTC)
    columns = history.c
    # Every value is bound once, with its column's type (ADR-305): the owner and the
    # discussion are read from the discussion's own row.
    kept = (
        select(
            literal(uuid4(), columns.id.type),
            Conversation.user_id,
            literal(message.id, columns.message_id.type),
            Conversation.id,
            literal(said.run_id, columns.run_id.type),
            literal(said.author, columns.author.type),
            literal(said.kind, columns.kind.type),
            literal(said.automated, columns.automated.type),
            literal(words, columns.words.type),
            literal(message.created_at, columns.written_at.type),
            literal(now, columns.created_at.type),
            literal(now, columns.updated_at.type),
        )
        .select_from(Conversation)
        .join(User, User.id == Conversation.user_id)
        .where(
            Conversation.id == message.conversation_id,
            User.exchange_history_enabled.is_(True),
        )
    )
    return (
        pg_insert(history)
        .from_select(
            [
                "id",
                "user_id",
                "message_id",
                "conversation_id",
                "run_id",
                "author",
                "kind",
                "automated",
                "words",
                "written_at",
                "created_at",
                "updated_at",
            ],
            kept,
        )
        .on_conflict_do_nothing(index_elements=["message_id"])
    )


async def purge_aged_exchanges(db: AsyncSession) -> dict[UUID, int]:
    """Erase what each account's history kept longer than its own count of days.

    Age alone decides (ADR-416): the switch stops the history from growing, never from
    emptying. Elapsed time is counted on absolute instants, on the application's
    clock, the one that stamped ``written_at``. One statement erases and counts: what
    it answers is one row per account, however many exchanges left.

    Args:
        db: The session the statement runs on; the caller commits.

    Returns:
        The exact number of exchanges each account lost; an account that lost none is
        absent.
    """
    history, accounts = ExchangeRecord.__table__, User.__table__
    now = datetime.now(UTC)
    kept_for = func.make_interval(
        0, 0, 0, 0, accounts.c.exchange_history_retention_days * _HOURS_A_DAY, type_=Interval()
    )
    erased = (
        delete(history)
        .where(
            history.c.user_id == accounts.c.id,
            # Bound once, typed: the comparison has no column to take a type from.
            history.c.written_at < literal(now, DateTime(timezone=True)) - kept_for,
        )
        .returning(history.c.user_id)
        .cte("erased")
    )
    counted = await db.execute(select(erased.c.user_id, func.count()).group_by(erased.c.user_id))
    return {owner: int(count) for owner, count in counted}


async def erase_exchanges(db: AsyncSession, owner: UUID) -> int:
    """Erase an account's whole exchange history, at the person's request.

    Args:
        db: The session the statement runs on; the caller commits.
        owner: The account.

    Returns:
        How many exchanges were erased, counted by the statement that erased them.
    """
    history = ExchangeRecord.__table__
    erased = delete(history).where(history.c.user_id == owner).returning(history.c.id).cte("erased")
    return int(await db.scalar(select(func.count()).select_from(erased)) or 0)


@dataclass(frozen=True, slots=True)
class ExchangeHistoryState:
    """An account's exchange history as its screen states it.

    Attributes:
        enabled: Whether what is said is kept.
        retention_days: The account's own count of days.
        total: The exact number of exchanges the history holds.
    """

    enabled: bool
    retention_days: int
    total: int


async def exchange_history_state(db: AsyncSession, owner: UUID) -> ExchangeHistoryState:
    """Read an account's switch, its count of days and the exact size of its history.

    Args:
        db: The session to read with.
        owner: The account.

    Returns:
        The state.

    Raises:
        NoResultFound: When the account does not exist; no state is guessed for it.
    """
    held = (
        select(func.count())
        .select_from(ExchangeRecord)
        .where(ExchangeRecord.user_id == User.id)
        .scalar_subquery()
    )
    enabled, days, total = (
        await db.execute(
            select(User.exchange_history_enabled, User.exchange_history_retention_days, held).where(
                User.id == owner
            )
        )
    ).one()
    return ExchangeHistoryState(enabled=bool(enabled), retention_days=int(days), total=int(total))


async def exchange_history_enabled(db: AsyncSession, owner: UUID) -> bool:
    """Whether an account keeps what is said — and so whether a reader may read it.

    The readers of the history read the switch where they read its rows (ADR-417); this
    is for a reader that must SAY the history was left out, which rows cannot tell.

    Args:
        db: The session to read with.
        owner: The account.

    Returns:
        The switch; False for an account that does not exist.
    """
    return bool(await db.scalar(select(User.exchange_history_enabled).where(User.id == owner)))


async def set_exchange_history(
    db: AsyncSession, owner: UUID, *, enabled: bool | None, retention_days: int | None
) -> None:
    """Write an account's switch, its count of days, or both.

    Switching the history off keeps what it holds: nothing new enters, and what was
    said ages out by the count. A shorter count erases, at the next nightly pass, what
    it leaves behind.

    Args:
        db: The session the statement runs on; the caller commits.
        owner: The account.
        enabled: The switch, or None to leave it.
        retention_days: The count, already held to its bounds by the write schema (the
            column's CHECK refuses anything else), or None to leave it.
    """
    changes: dict[str, bool | int] = {}
    if enabled is not None:
        changes["exchange_history_enabled"] = enabled
    if retention_days is not None:
        changes["exchange_history_retention_days"] = retention_days
    if changes:
        # Synchronized with the session: an account row it holds reads the change at once.
        await db.execute(update(User).where(User.id == owner).values(**changes))
