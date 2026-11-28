"""Cumulative private voice time of one language session."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import Interval, func, select, type_coerce
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.conversations.live_models import LiveReservation
from src.domains.training.errors import refuse


async def remaining_duration(db: AsyncSession, owner: UUID, attempt: UUID) -> timedelta:
    """Use closed SQL reservation instants, never a browser's indicative billing meter."""
    spent = await db.scalar(
        select(
            func.sum(
                type_coerce(LiveReservation.closed_at - LiveReservation.created_at, Interval())
            )
        ).where(
            LiveReservation.user_id == owner,
            LiveReservation.attempt_id == attempt,
            LiveReservation.closed_at.is_not(None),
        )
    )
    remaining = timedelta(seconds=settings.language_quarter_live_max_seconds) - (
        spent or timedelta()
    )
    if remaining.total_seconds() < 1:
        refuse("language_live_duration_spent")
    return remaining
