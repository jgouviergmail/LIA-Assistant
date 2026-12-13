"""What a person's new message directly follows in a discussion.

A proactive notification is archived in the discussion it reached, and the graph
never wrote it. When the person next writes there, the newest row they could see
says what they are writing UNDER: a notification standing last is the last thing
that was said to them. One tail read on the ``(conversation_id, created_at)``
index, taken before the request itself joins the discussion.

Lives in its own module: ``conversations/repository.py`` sits one file-size
ratchet away from its frozen cap (the reason ``activity_probe`` gives).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_TARGET_ID
from src.domains.conversations.message_reads import visible_only
from src.domains.conversations.models import ConversationMessage


@dataclass(frozen=True, slots=True)
class ReplyTarget:
    """The row a new message follows.

    Attributes:
        message_type: Its archived ``type`` (``proactive_heartbeat``, …), or None
            for a row that carries none — an ordinary answer, a typed request.
        target_id: The id its card points at, as archived, or None.
        created_at: When it was said.
    """

    message_type: str | None
    target_id: str | None
    created_at: datetime


async def latest_visible_message(db: AsyncSession, conversation_id: UUID) -> ReplyTarget | None:
    """The newest row of a discussion the person could see.

    A run's hidden rows are archived in the same discussion (ADR-276) and are
    not what a person answers, so they are stepped over.

    Args:
        db: The caller's session.
        conversation_id: The discussion the new message is written in.

    Returns:
        What stands last, or None for an empty discussion.
    """
    statement = (
        visible_only(
            select(ConversationMessage.message_metadata, ConversationMessage.created_at).where(
                ConversationMessage.conversation_id == conversation_id
            ),
            include_hidden=False,
        )
        .order_by(ConversationMessage.created_at.desc(), ConversationMessage.id.desc())
        .limit(1)
    )
    row = (await db.execute(statement)).first()
    if row is None:
        return None
    metadata = row.message_metadata or {}
    message_type, target_id = metadata.get("type"), metadata.get(FIELD_TARGET_ID)
    return ReplyTarget(
        message_type=message_type if isinstance(message_type, str) else None,
        target_id=target_id if isinstance(target_id, str) else None,
        created_at=row.created_at,
    )


__all__ = ["ReplyTarget", "latest_visible_message"]
