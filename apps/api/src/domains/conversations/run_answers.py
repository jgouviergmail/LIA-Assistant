"""The message a run wrote in a discussion: what a notification about the run points at.

A routine answers through an ordinary turn, so its answer is archived by the turn and
the notice that tells the person about it (ADR-406) can only name it afterwards, by the
run it belongs to. The read rides ``ix_conversation_messages_run_position`` — the
discussion, then the run id as that index spells it — and returns only what the chat
shows: a run's hidden synthetic question is never its answer.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_TURN_NOTE
from src.domains.conversations.models import ConversationMessage


async def answer_of_run(
    db: AsyncSession, *, conversation_id: UUID, run_id: str
) -> ConversationMessage | None:
    """The last visible assistant message a run wrote in a discussion.

    Args:
        db: A session to read with.
        conversation_id: The discussion the run answered in.
        run_id: The run.

    Returns:
        The message, or None when the run left no visible answer there.
    """
    run_of_message = ConversationMessage.message_metadata.op("->>")(literal_column("'run_id'"))
    return (
        await db.execute(
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation_id,
                run_of_message == run_id,
                ConversationMessage.role == "assistant",
                ConversationMessage.hidden.is_(False),
            )
            .order_by(ConversationMessage.created_at.desc(), ConversationMessage.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def latest_row_of_run(
    db: AsyncSession, *, conversation_id: UUID, run_id: str, since: datetime | None
) -> ConversationMessage | None:
    """The last visible assistant row a run wrote in a discussion, its turn notes left out.

    What a person's own device waits for (external access): the answer, or the question the
    run stopped on (``hitl_question``), whichever came last. ``since`` is when the device's
    request was issued: an earlier question of a resumed run predates it.

    Args:
        db: A session to read with.
        conversation_id: The discussion the run answered in.
        run_id: The run.
        since: The earliest instant a row may carry; None for the whole run.

    Returns:
        The row, or None when the run left no visible one there.
    """
    run_of_message = ConversationMessage.message_metadata.op("->>")(literal_column("'run_id'"))
    note = ConversationMessage.message_metadata.op("->>")(literal_column(f"'{FIELD_TURN_NOTE}'"))
    statement = select(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation_id,
        run_of_message == run_id,
        ConversationMessage.role == "assistant",
        ConversationMessage.hidden.is_(False),
        note.is_distinct_from("true"),
    )
    if since is not None:
        statement = statement.where(ConversationMessage.created_at >= since)
    return (
        await db.execute(
            statement.order_by(
                ConversationMessage.created_at.desc(), ConversationMessage.id.desc()
            ).limit(1)
        )
    ).scalar_one_or_none()


__all__ = ["answer_of_run", "latest_row_of_run"]
