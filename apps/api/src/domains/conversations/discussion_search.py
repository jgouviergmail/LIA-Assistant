"""Find what was said across every discussion of an account — one door for the field and the tool.

The chat's history search (QW-2) read ONE discussion, the one on screen. Since
annexes exist (ADR-378), what a person said lives in several discussions, and
neither the search field nor the assistant could find it in another one. This
module is the read both ask — the only one: the history page lost its own word
filter (ADR-378 amendment 2026-11-13).

What it reads is everything the account said and was told, each message ONCE
(ADR-417):

- where the chat still shows it: the account's own discussions, Main and annexes,
  that are not deleted, and only what the chat shows of them (``visible_only``,
  ``shown_history_only``) — a run's hidden rows and blank progress rows are never
  found;
- otherwise as the exchange history kept it (ADR-416): the words of a discussion
  since reset or deleted, for an account whose history is on. The switch is read
  where the rows are read: a history switched off is read by no search.

One statement over both, so a message that leaves its discussion between two
reads is never served twice nor lost. The matching is the one every search over
what was said or remembered uses (``containing_every_word``: every word of the
search, in any order, case- and accent-insensitive, wildcards literal — ADR-417
amendment 2026-12-24), so the field and the tool can never disagree on what
« contains » means. Newest first, the ordering ending on the message's
identifier, resumed by a keyset (ADR-185): a page and whether more follow —
never a count it did not take.

A search that finds nothing can be told why (``words_never_said``): which of its
words no message holds.

The assistant's lookup names the run it belongs to: its question is archived
before the run (ADR-117) and would otherwise be its first match.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Row,
    Select,
    String,
    Subquery,
    and_,
    case,
    false,
    func,
    literal,
    select,
    true,
    tuple_,
    union_all,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.conversation_target import ConversationKind
from src.core.field_names import FIELD_IS_AUTOMATED_SOURCE, FIELD_RUN_ID
from src.core.sql_search import containing_every_word, folded, holds, search_words
from src.domains.conversations.exchange_history_models import (
    AUTHOR_BY_ROLE,
    ExchangeAuthor,
    ExchangeRecord,
)
from src.domains.conversations.message_reads import (
    shown_history_only,
    visible_only,
)
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.users.models import User
from src.infrastructure.database.keyset import Keyset, older_than

#: Who said it → the archive's role of a row, the vocabulary a hit speaks.
_ROLE_BY_AUTHOR = {author: role for role, author in AUTHOR_BY_ROLE.items()}


@dataclass(frozen=True, slots=True)
class DiscussionHit:
    """One message, with the discussion it was said in.

    Attributes:
        message_id: The message.
        role: ``user`` (the person) or ``assistant``.
        content: The message as stored where the chat still shows it; its words, as
            the exchange history kept them, once it left its discussion.
        created_at: When it was written (UTC).
        conversation_id: The discussion it was said in.
        conversation_kind: Main or an annex; None when that discussion was deleted
            since.
        conversation_title: The annex's title; None for Main, whose label is
            translated by its reader, and for a discussion deleted since (its title
            left with it).
        conversation_revision: The discussion's current generation; None when it was
            deleted since.
        in_discussion: Whether the chat still shows it there. False: its discussion
            was reset or deleted since, and the history alone holds its words.
        automated: A routine's instruction replayed by the scheduler, not words the
            person typed then.
    """

    message_id: UUID
    role: str
    content: str
    created_at: datetime
    conversation_id: UUID
    conversation_kind: ConversationKind | None
    conversation_title: str | None
    conversation_revision: int | None
    in_discussion: bool = True
    automated: bool = False


@dataclass(frozen=True, slots=True)
class DiscussionSearchPage:
    """A page of hits, newest first, and whether older ones follow."""

    hits: list[DiscussionHit]
    has_more: bool


@dataclass(frozen=True, slots=True)
class DiscussionSurroundings:
    """What was said around a message, in the discussion it was said in.

    Attributes:
        hits: The messages, oldest first, the one asked about among them.
        anchor: The message asked about.
        earlier: Whether more was said before the first one read.
        later: Whether more was said after the last one read.
    """

    hits: list[DiscussionHit]
    anchor: UUID
    earlier: bool
    later: bool


def _everything_said(user_id: UUID) -> Subquery:
    """Every message the account may read again, once: shown, or kept after its discussion.

    Args:
        user_id: The account — and no other's.

    Returns:
        A subquery of ``message_id, role, content, said_at, conversation_id, kind,
        title, revision, in_discussion, automated, run_id``.
    """
    shown = shown_history_only(
        visible_only(
            select(
                ConversationMessage.id.label("message_id"),
                ConversationMessage.role.label("role"),
                ConversationMessage.content.label("content"),
                ConversationMessage.created_at.label("said_at"),
                Conversation.id.label("conversation_id"),
                Conversation.kind.label("kind"),
                Conversation.title.label("title"),
                Conversation.revision.label("revision"),
                true().label("in_discussion"),
                # The mark the archive wrote as a JSON boolean, never a value's truthiness.
                func.coalesce(
                    ConversationMessage.message_metadata.contains(
                        {FIELD_IS_AUTOMATED_SOURCE: True}
                    ),
                    false(),
                ).label("automated"),
                ConversationMessage.message_metadata[FIELD_RUN_ID].astext.label("run_id"),
            )
            .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
            .where(Conversation.user_id == user_id, Conversation.deleted_at.is_(None)),
            include_hidden=False,
        )
    )
    # A kept exchange is served only once the chat no longer shows its message: the
    # same discussion test as above, on aliases of their own. The row's own tests need
    # no twin here: the history keeps a message that was visible and worded when it was
    # archived, and neither changes afterwards (ADR-416), so a message still standing
    # in a live discussion is always one the branch above serves.
    its_message, its_discussion = aliased(ConversationMessage), aliased(Conversation)
    still_shown = (
        select(literal(1))
        .select_from(its_message)
        .join(its_discussion, its_discussion.id == its_message.conversation_id)
        .where(its_message.id == ExchangeRecord.message_id, its_discussion.deleted_at.is_(None))
        .exists()
    )
    said_in = aliased(Conversation)
    kept = (
        select(
            ExchangeRecord.message_id,
            case(
                (
                    ExchangeRecord.author == ExchangeAuthor.PERSON,
                    literal(_ROLE_BY_AUTHOR[ExchangeAuthor.PERSON], String()),
                ),
                else_=literal(_ROLE_BY_AUTHOR[ExchangeAuthor.LIA], String()),
            ),
            ExchangeRecord.words,
            ExchangeRecord.written_at,
            ExchangeRecord.conversation_id,
            said_in.kind,
            said_in.title,
            said_in.revision,
            false(),
            ExchangeRecord.automated,
            ExchangeRecord.run_id,
        )
        # The account's switch, read where its rows are: a history switched off is
        # read by no one but its own screen (ADR-416, ADR-417).
        .join(
            User,
            and_(User.id == ExchangeRecord.user_id, User.exchange_history_enabled.is_(True)),
        )
        # A reset discussion is still there and names what it said before; a deleted
        # one is not, and its title left with it.
        .outerjoin(
            said_in,
            and_(
                said_in.id == ExchangeRecord.conversation_id,
                said_in.user_id == ExchangeRecord.user_id,
                said_in.deleted_at.is_(None),
            ),
        ).where(ExchangeRecord.user_id == user_id, ~still_shown)
    )
    return union_all(shown, kept).subquery("said")


def _hit(row: Row[Any]) -> DiscussionHit:
    """A row of :func:`_everything_said` as the door hands it."""
    secondary = row.kind is ConversationKind.SECONDARY
    return DiscussionHit(
        message_id=row.message_id,
        role=row.role,
        content=row.content,
        created_at=row.said_at,
        conversation_id=row.conversation_id,
        conversation_kind=row.kind,
        conversation_title=row.title if secondary else None,
        conversation_revision=row.revision,
        in_discussion=bool(row.in_discussion),
        automated=bool(row.automated),
    )


def _narrowed[S: Select[Any]](
    stmt: S,
    said: Subquery,
    *,
    excluding_run: str | None,
    said_by: ExchangeAuthor | None,
    since: datetime | None,
    until: datetime | None,
) -> S:
    """A read of what was said, kept to one author, a period, and outside one run.

    The narrowing a search and the account of its emptiness share
    (:func:`search_discussions`, :func:`words_never_said`): the words apart.
    """
    if said_by is not None:
        stmt = stmt.where(said.c.role == _ROLE_BY_AUTHOR[said_by])
    if since is not None:
        stmt = stmt.where(said.c.said_at >= since)
    if until is not None:
        stmt = stmt.where(said.c.said_at < until)
    if excluding_run:
        stmt = stmt.where(said.c.run_id.is_distinct_from(excluding_run))
    return stmt


async def search_discussions(
    db: AsyncSession,
    user_id: UUID,
    search: str | None,
    *,
    limit: int,
    before: Keyset | None = None,
    excluding_run: str | None = None,
    said_by: ExchangeAuthor | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> DiscussionSearchPage:
    """What the account said and was told, newest first, narrowed as asked.

    Args:
        db: A session; the read is one statement, no transaction is kept.
        user_id: The account whose discussions are searched — and no other's.
        search: The words to find, every one of them, in any order
            (``core.sql_search.containing_every_word``), or None for no word filter
            (a period, an author); a blank term is refused, since it would match
            everything.
        limit: The page size.
        before: Where the page resumes (the last hit served), or None.
        excluding_run: A run whose own rows are left out — the lookup's
            question, archived before it ran.
        said_by: Keep what the person said, or what LIA did; None keeps both.
        since: Keep what was said at or after this instant; None for no bound.
        until: Keep what was said before this instant; None for no bound.

    Returns:
        The page and whether more hits follow.

    Raises:
        ValueError: ``search`` is blank.
    """
    if search is not None and not search.strip():
        raise ValueError("a blank search would match every message")
    said = _everything_said(user_id)
    stmt = _narrowed(
        select(said),
        said,
        excluding_run=excluding_run,
        said_by=said_by,
        since=since,
        until=until,
    )
    if search is not None:
        stmt = stmt.where(containing_every_word(search, said.c.content))
    if before is not None:
        stmt = stmt.where(older_than(said.c.said_at, said.c.message_id, before))
    stmt = stmt.order_by(said.c.said_at.desc(), said.c.message_id.desc())
    rows = (await db.execute(stmt.limit(limit + 1))).all()
    return DiscussionSearchPage(
        hits=[_hit(row) for row in rows[:limit]], has_more=len(rows) > limit
    )


async def words_never_said(
    db: AsyncSession,
    user_id: UUID,
    search: str,
    *,
    excluding_run: str | None = None,
    said_by: ExchangeAuthor | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> tuple[str, ...]:
    """The words of a search that nothing it could have found holds.

    Why an empty search is empty (a source says why it has nothing, ADR-292): a search
    finds a message holding EVERY one of its words, so a single word no message holds
    empties it. Read over what :func:`search_discussions` reads, narrowed as that
    search was — its page apart: a word said anywhere in what it read is said.

    Args:
        db: A session; one aggregate statement, no transaction is kept.
        user_id: The account whose discussions were searched — and no other's.
        search: The words that found nothing.
        excluding_run: The run left out of the search — whose own question, archived
            before it, holds every word it asks about.
        said_by: The author the search kept; None for both.
        since: The search's lower bound; None for none.
        until: The search's upper bound; None for none.

    Returns:
        The words no message holds, in the order typed. Empty when each is held by one:
        they are then never said together.

    Raises:
        ValueError: ``search`` is blank.
    """
    words = search_words(search)
    if not words:
        raise ValueError("a blank search names no word")
    said = _everything_said(user_id)
    # Each message is folded ONCE whatever the number of words: the fence (``OFFSET 0``)
    # keeps the planner from copying the fold into every aggregate below — measured on
    # the development database, half the time at thirteen words.
    read = (
        _narrowed(
            select(folded(said.c.content).label("words")),
            said,
            excluding_run=excluding_run,
            said_by=said_by,
            since=since,
            until=until,
        )
        .offset(0)
        .subquery()
    )
    # One pass over what was said; nothing said at all leaves every aggregate NULL.
    held = [func.coalesce(func.bool_or(holds(read.c.words, word)), false()) for word in words]
    found = (await db.execute(select(*held))).one()
    return tuple(word for word, is_held in zip(words, found, strict=True) if not is_held)


async def position_of(db: AsyncSession, user_id: UUID, message_id: UUID) -> Keyset | None:
    """Where a message stands among what the account may read again.

    The position a search resumes after (its ``before``), for a reader that names the
    last message it was served rather than carrying a cursor.

    Args:
        db: A session; one read.
        user_id: The account the message must belong to.
        message_id: The message.

    Returns:
        The position, or None when the account holds no such message.
    """
    said = _everything_said(user_id)
    found = (
        await db.execute(
            select(said.c.said_at, said.c.message_id).where(said.c.message_id == message_id)
        )
    ).one_or_none()
    return Keyset(at=found.said_at, id=found.message_id) if found is not None else None


async def read_around(
    db: AsyncSession, user_id: UUID, message_id: UUID, *, span: int
) -> DiscussionSurroundings | None:
    """What was said just before and after a message, in the discussion it was said in.

    Reads what :func:`search_discussions` reads: the discussion as the chat still
    shows it, and what the history kept of it before a reset or a delete.

    Args:
        db: A session; three reads, no transaction is kept.
        user_id: The account the message must belong to.
        message_id: The message asked about.
        span: The most messages read on each side of it.

    Returns:
        The messages, oldest first, and whether more was said on either side; None
        when the account holds no such message.
    """
    said = _everything_said(user_id)
    asked = (await db.execute(select(said).where(said.c.message_id == message_id))).one_or_none()
    if asked is None:
        return None
    here = (asked.said_at, asked.message_id)
    position = tuple_(said.c.said_at, said.c.message_id)
    same_discussion = said.c.conversation_id == asked.conversation_id
    # One more than asked on each side: whether more was said there, without a count.
    before = (
        await db.execute(
            select(said)
            .where(same_discussion, position < here)
            .order_by(said.c.said_at.desc(), said.c.message_id.desc())
            .limit(span + 1)
        )
    ).all()
    after = (
        await db.execute(
            select(said)
            .where(same_discussion, position > here)
            .order_by(said.c.said_at.asc(), said.c.message_id.asc())
            .limit(span + 1)
        )
    ).all()
    read = [*reversed(before[:span]), asked, *after[:span]]
    return DiscussionSurroundings(
        hits=[_hit(row) for row in read],
        anchor=asked.message_id,
        earlier=len(before) > span,
        later=len(after) > span,
    )
