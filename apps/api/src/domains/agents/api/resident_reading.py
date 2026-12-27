"""What the door reads for the holder of a lived-in account (spec 2026-12-22, « The door »).

Two reads, both of what the chat shows and nothing else (a hidden row is a run's, never
the account's), both handed back as plain text through the one plain-text door:

- :func:`arrivals` — what LIA wrote to the account after an instant, in any of its active
  discussions, that no turn of the holder asked for: a reminder that fired, a routine's
  result, a peer's message, a proactive word. The answers to the holder's own turns carry
  the session's stamp (``run_origin.with_origin_stamp``) and are left out: it has read
  them. The count is exact whatever is shown, and comes from the statement that reads the
  page (ADR-185).
- :func:`read_discussion` — the last messages of one discussion, oldest first.

A notice of the banner that points at a message IS that message (ADR-406): it is counted
once, as the message. A notice that points at a received SMS is not read here — an account
a model lives in has no device.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.sql import Select

from src.core.constants import RESIDENT_READ_DISCUSSION_MAX_MESSAGES
from src.core.conversation_selection import ConversationSelection
from src.core.exceptions import ResourceConflictError, ResourceNotFoundError
from src.core.field_names import FIELD_RESIDENT
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.models import Conversation, ConversationMessage
from src.infrastructure.database.session import get_db_context
from src.infrastructure.resident.assistant_gateway import (
    Arrival,
    Arrivals,
    DiscussionMessage,
    DiscussionReading,
    DiscussionRef,
)

_ASSISTANT = "assistant"
_HOLDER = "user"


def _shown_to_the_account(user_id: UUID) -> Select[tuple[ConversationMessage]]:
    """The messages the chat shows of an account's active discussions."""
    return (
        select(ConversationMessage)
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(
            Conversation.user_id == user_id,
            Conversation.deleted_at.is_(None),
            ConversationMessage.hidden.is_(False),
        )
    )


async def arrivals(user_id: UUID, since: datetime, shown: int) -> Arrivals:
    """What LIA wrote to the account after an instant, its holder's own turns left out.

    Args:
        user_id: The account.
        since: The instant of the last reading; only what was written after it arrives.
        shown: How many to hand back, the oldest first; 0 asks for the count alone.

    Returns:
        The exact count, the first arrivals as plain text, and the instant of the
        newest of all of them — from one statement, so the three agree.
    """
    total = func.count().over().label("total")
    newest = func.max(ConversationMessage.created_at).over().label("newest")
    statement = (
        _shown_to_the_account(user_id)
        .add_columns(total, newest)
        .where(
            ConversationMessage.role == _ASSISTANT,
            ConversationMessage.created_at > since,
            # A missing metadata object is SQL NULL, and `NULL ? key` is NULL: the row
            # is kept by « is not true », where « not » would have dropped it.
            ConversationMessage.message_metadata.has_key(FIELD_RESIDENT).isnot(True),
        )
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
        # One row is always asked: it carries the total, even when none is shown.
        .limit(max(shown, 1))
    )
    async with get_db_context() as db:
        rows = (await db.execute(statement)).all()
    if not rows:
        return Arrivals(0, (), None)
    return Arrivals(
        rows[0].total,
        tuple(
            Arrival(
                conversation_id=row.ConversationMessage.conversation_id,
                written_at=row.ConversationMessage.created_at,
                text=markdown_to_plain_text(row.ConversationMessage.content).strip(),
            )
            for row in rows[:shown]
        ),
        rows[0].newest,
    )


async def read_discussion(
    user_id: UUID, discussion: DiscussionRef | None, last: int
) -> DiscussionReading | None:
    """The last messages of one discussion, oldest first.

    Args:
        user_id: The account.
        discussion: Which discussion; None names the main one.
        last: How many, at most ``RESIDENT_READ_DISCUSSION_MAX_MESSAGES``.

    Returns:
        The discussion's exact size and its last messages as plain text; an empty
        reading for an account that never spoke; None when the discussion is no longer
        what its reference names (reset, removed, or never the account's).
    """
    selection = (
        ConversationSelection()
        if discussion is None
        else ConversationSelection(
            conversation_id=discussion.conversation_id, conversation_revision=discussion.revision
        )
    )
    total = func.count().over().label("total")
    async with get_db_context() as db:
        try:
            target = await ConversationCatalogueService(db).resolve_target(user_id, selection)
        except ResourceConflictError, ResourceNotFoundError:
            return None
        if target is None:
            return DiscussionReading(0, ())
        rows = (
            await db.execute(
                _shown_to_the_account(user_id)
                .add_columns(total)
                .where(
                    ConversationMessage.conversation_id == target.id,
                    ConversationMessage.role.in_((_ASSISTANT, _HOLDER)),
                )
                .order_by(ConversationMessage.created_at.desc(), ConversationMessage.id.desc())
                .limit(max(1, min(last, RESIDENT_READ_DISCUSSION_MAX_MESSAGES)))
            )
        ).all()
    if not rows:
        return DiscussionReading(0, ())
    return DiscussionReading(
        rows[0].total,
        tuple(
            DiscussionMessage(
                written_at=message.created_at,
                mine=message.role == _HOLDER,
                text=markdown_to_plain_text(message.content).strip(),
            )
            for message, _ in reversed(rows)
        ),
    )
