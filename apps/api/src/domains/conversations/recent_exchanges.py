"""The last visible exchanges of the person's discussion, as words (ADR-407).

One door for every out-of-turn writer that speaks into the person's discussion: the
owner call and Live direct read them as a context section, the interest and heartbeat
notifications to open from where the conversation stands (through
``shared/conversation_opening``, which files that read and renders it for a model). Read
through the repository — visible rows only: a run's hidden rows are LIA's brief, not the
person's exchange, and neither is what the instance tells its administrators
(``message_reads.without_administration_notices``) — in the discussion the person is in
(their Main, from its cache) unless the caller names one it checked.

An assistant answer is often an HTML card or Markdown: what is kept is its WORDS,
flattened by the caller's own flattener (a voice reads prose, a model reads
Markdown), its whitespace collapsed and cut to the caller's size. How an exchange is
stamped and labelled is the caller's: a voice says the time in the person's words, a
model reads the one stamp of ADR-381.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Exchange:
    """One visible message of the discussion, as words.

    Attributes:
        written_at: When it was written (aware), None when the row carries no instant.
        role: Who wrote it, as the archive says (``user``, ``assistant``).
        text: Its words, flattened, whitespace collapsed, cut to the caller's size.
    """

    written_at: datetime | None
    role: str
    text: str


async def read_recent_exchanges(
    user_id: UUID,
    *,
    flatten: Callable[[str], str],
    limit: int,
    max_chars: int,
    conversation_id: UUID | None = None,
) -> list[Exchange]:
    """The last visible exchanges of the person's discussion, oldest first.

    Args:
        user_id: The person.
        flatten: Turns a stored message (an HTML card, Markdown) into the words its
            reader reads.
        limit: The most rows read, notices of the administration not counted.
        max_chars: The most characters an exchange keeps.
        conversation_id: A discussion the caller already checked is the person's;
            their Main when omitted.

    Returns:
        The exchanges, oldest first; a row with no words is left out, and a person
        with no discussion has none.
    """
    from src.domains.conversations.repository import ConversationRepository
    from src.infrastructure.cache.conversation_cache import get_conversation_id_cached
    from src.infrastructure.database.session import get_db_context

    if conversation_id is None:
        cached = await get_conversation_id_cached(user_id)
        conversation_id = UUID(cached) if cached is not None else None
    if conversation_id is None:
        return []
    async with get_db_context() as db:
        rows = await ConversationRepository(db).get_messages_for_conversation(
            UUID(str(conversation_id)),
            limit=limit,
            order_desc=True,
            administration_notices=False,
        )
    exchanges: list[Exchange] = []
    for row in reversed(list(rows)):
        text = " ".join(flatten(str(getattr(row, "content", "") or "")).split())
        if text:
            exchanges.append(
                Exchange(
                    written_at=getattr(row, "created_at", None),
                    role=str(row.role),
                    text=text[:max_chars],
                )
            )
    return exchanges


__all__ = ["Exchange", "read_recent_exchanges"]
