"""Direct indexed aggregation of received invoices and ALL outstanding holds."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_SPEND_LOCK_SCOPE
from src.domains.news.errors import NewsError, refuse
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import NewsCallState, NewsWorkClass
from src.domains.news.ownership import lock_news_owner
from src.domains.news.preferences import NewsPreferencesService
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock


async def lock_news_spend(db: AsyncSession, owner: UUID) -> None:
    """One fixed lock order for admission, dispatch and reconciliation; no network under it."""
    await hold_owner_lock(db, NEWS_SPEND_LOCK_SCOPE, INSTANCE_OWNER)
    await lock_news_owner(db, owner)


@dataclass(frozen=True, slots=True)
class NewsExposure:
    """An account's amount of one funding class, including unsettled debt."""

    work_class: NewsWorkClass
    account: Decimal


async def read_exposure(
    db: AsyncSession, owner: UUID, *, now: datetime
) -> tuple[NewsExposure, ...]:
    """A UTC day's real usage plus every open reservation, without a date filter on holds."""
    if now.tzinfo is None:
        raise ValueError("news_aware_instant_required")
    start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    open_hold = NewsJobCall.settled_at.is_(None)
    invoice = (NewsJobCall.received_at >= start) & (
        NewsJobCall.received_at < start + timedelta(days=1)
    )
    amount = case((open_hold, NewsJobCall.reserved_eur), else_=NewsJobCall.actual_eur)
    rows = (
        await db.execute(
            select(
                NewsJobCall.work_class,
                func.coalesce(func.sum(amount), 0),
            )
            .where(
                NewsJobCall.user_id == owner,
                or_(open_hold, (NewsJobCall.state == NewsCallState.APPLIED) & invoice),
            )
            .group_by(NewsJobCall.work_class)
        )
    ).all()
    return tuple(NewsExposure(row[0], row[1]) for row in rows)


async def enforce_news_room(
    db: AsyncSession,
    owner: UUID,
    work_class: NewsWorkClass,
    additional: Decimal,
    *,
    now: datetime,
) -> None:
    """A reprice supplies only its delta: an existing hold is never counted twice."""
    exposure = await read_exposure(db, owner, now=now)
    preferences = await NewsPreferencesService(db).read_preferences(owner)
    limits = (
        (frozenset(NewsWorkClass), Decimal(1)),
        (
            frozenset((NewsWorkClass.AUTOMATIC, NewsWorkClass.OPTIONAL)),
            settings.news_background_share,
        ),
        (frozenset((NewsWorkClass.OPTIONAL,)), settings.news_optional_share),
    )
    for classes, share in limits:
        if work_class not in classes:
            continue
        account = sum((row.account for row in exposure if row.work_class in classes), Decimal(0))
        if account + additional > preferences.account_daily_eur * share:
            refuse(NewsError.BUDGET_LIMIT, 429)
