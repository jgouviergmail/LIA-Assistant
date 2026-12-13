"""What proactive notifications met, offered to the habits domain (ADR-375).

The « review your notifications » proposal asks only after many notifications
met no reaction at all. ``heartbeat`` imports habits, so this reader is
installed into ``habits.usage_ports`` at import and again by the boot.

A reaction is a thumb, or an answer typed right under the notification while it
was fresh (amendment 2026-12-08): nobody gives a thumb, so reading the thumb
alone opened the proposal for everyone at twenty notifications, the people who
answer each one included.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import HEARTBEAT_REPLY_WINDOW_MINUTES
from src.domains.habits.proposal_rules import ProactiveFeedback
from src.domains.habits.usage_ports import install_proactive_feedback_reader
from src.domains.heartbeat.models import HeartbeatNotification


async def read_proactive_feedback(
    db: AsyncSession, user_id: UUID, since: datetime
) -> ProactiveFeedback:
    """The proactive notifications sent since an instant, and how many met a reaction.

    Args:
        db: The caller's session.
        user_id: The person.
        since: The window's start (UTC).

    Returns:
        The two exact counts: a notification that got a thumb AND an answer
        counts once.
    """
    answered_while_fresh = and_(
        HeartbeatNotification.replied_at.is_not(None),
        HeartbeatNotification.replied_at
        <= HeartbeatNotification.created_at + timedelta(minutes=HEARTBEAT_REPLY_WINDOW_MINUTES),
    )
    reacted_to = or_(HeartbeatNotification.user_feedback.is_not(None), answered_while_fresh)
    sent, reacted = (
        await db.execute(
            select(func.count(), func.count().filter(reacted_to)).where(
                HeartbeatNotification.user_id == user_id,
                HeartbeatNotification.created_at >= since,
            )
        )
    ).one()
    return ProactiveFeedback(sent=int(sent), reacted=int(reacted))


install_proactive_feedback_reader(read_proactive_feedback)
