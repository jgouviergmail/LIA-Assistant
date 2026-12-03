"""Fair personal sweep cursors; only source/job claims confer authority for external effects."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import DateTime, Interval, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.access import news_enabled
from src.domains.news.models import NewsPreferences
from src.domains.news.preferences import effective_preferences
from src.domains.users.models import User


async def take_due_accounts(db: AsyncSession, *, now: datetime, limit: int) -> tuple[UUID, ...]:
    """Advance a bounded disjoint cohort before any wait; a crash defers to the next interval.

    This is a fairness cursor, not a work claim: subsequent collection and paid work retain
    their own fenced, durable authority. The caller commits and closes before serving it.
    """
    if now.tzinfo is None:
        raise ValueError("news_aware_instant_required")
    if limit <= 0 or not await news_enabled(db):
        return ()
    interval = func.coalesce(
        NewsPreferences.sweep_seconds, effective_preferences(None).sweep_seconds
    ) * literal(timedelta(seconds=1), type_=Interval())
    rows = tuple(
        (
            await db.scalars(
                select(NewsPreferences)
                .join(User, User.id == NewsPreferences.user_id)
                .where(
                    NewsPreferences.enabled.is_(True),
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                    or_(
                        NewsPreferences.last_sweep_at.is_(None),
                        NewsPreferences.last_sweep_at
                        <= literal(now, type_=DateTime(timezone=True)) - interval,
                    ),
                )
                .order_by(NewsPreferences.last_sweep_at.asc().nullsfirst(), NewsPreferences.user_id)
                .limit(limit)
                .with_for_update(of=NewsPreferences, skip_locked=True)
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    for row in rows:
        row.last_sweep_at = now
    await db.flush()
    return tuple(row.user_id for row in rows)
