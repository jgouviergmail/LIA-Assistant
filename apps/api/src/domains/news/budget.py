"""Direct indexed aggregation of received invoices, ALL outstanding holds and the day's judgements.

The account's daily allowance is the one bound of what News asks of a model, whatever asks
it: a durable job's calls (received invoices and open holds) and the category judgements the
decision provider billed today, read from the usage ledger where its door files them
(ADR-402 amendment (n)).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_SPEND_LOCK_SCOPE
from src.domains.chat.models import TokenUsageLog
from src.domains.news.errors import NewsError, refuse
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import NewsCallState, NewsWorkClass
from src.domains.news.labels.verdict import JUDGED_AS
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
    """A UTC day's real usage plus every open reservation, without a date filter on holds.

    The day's category judgements are automatic work: the decision door bills each one as it
    answers, so they hold nothing and count at their invoice.
    """
    if now.tzinfo is None:
        raise ValueError("news_aware_instant_required")
    start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    open_hold = NewsJobCall.settled_at.is_(None)
    invoice = (NewsJobCall.received_at >= start) & (NewsJobCall.received_at < end)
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
    judged = await db.scalar(
        select(func.coalesce(func.sum(TokenUsageLog.cost_eur), 0)).where(
            TokenUsageLog.user_id == owner,
            TokenUsageLog.llm_type == JUDGED_AS,
            TokenUsageLog.created_at >= start,
            TokenUsageLog.created_at < end,
        )
    )
    return (
        *(NewsExposure(row[0], row[1]) for row in rows),
        NewsExposure(NewsWorkClass.AUTOMATIC, Decimal(judged or 0)),
    )


def _limits() -> tuple[tuple[frozenset[NewsWorkClass], Decimal], ...]:
    """The allowance's shares: everything, then automatic work, then optional work within it."""
    return (
        (frozenset(NewsWorkClass), Decimal(1)),
        (
            frozenset((NewsWorkClass.AUTOMATIC, NewsWorkClass.OPTIONAL)),
            settings.news_background_share,
        ),
        (frozenset((NewsWorkClass.OPTIONAL,)), settings.news_optional_share),
    )


async def news_room(
    db: AsyncSession, owner: UUID, work_class: NewsWorkClass, *, now: datetime
) -> Decimal:
    """What one more expense of a class may still take from the account's day.

    Args:
        db: The caller's transaction.
        owner: The account whose allowance is read.
        work_class: Who would spend: an act the person asked for, automatic or optional work.
        now: The instant the UTC day is read at.

    Returns:
        The smallest room the class's shares leave; zero or less when one of them is spent.
    """
    exposure = await read_exposure(db, owner, now=now)
    allowance = (await NewsPreferencesService(db).read_preferences(owner)).account_daily_eur
    return min(
        allowance * share
        - sum((row.account for row in exposure if row.work_class in classes), Decimal(0))
        for classes, share in _limits()
        if work_class in classes
    )


async def enforce_news_room(
    db: AsyncSession,
    owner: UUID,
    work_class: NewsWorkClass,
    additional: Decimal,
    *,
    now: datetime,
) -> None:
    """A reprice supplies only its delta: an existing hold is never counted twice.

    A refusal of work nobody asked for is an ordinary outcome, logged as information; a
    person's own act refused is a warning.
    """
    if additional > await news_room(db, owner, work_class, now=now):
        refuse(
            NewsError.BUDGET_LIMIT,
            429,
            log_level="warning" if work_class == NewsWorkClass.INTERACTIVE else "info",
        )
