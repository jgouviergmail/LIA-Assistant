"""One SQL vocabulary for personal access and shared evidence retention."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import DateTime, Integer, Interval, SQLColumnExpression, cast, func, literal, select
from sqlalchemy.sql import ColumnElement

from src.domains.news.models import NewsArticle, NewsPreferences, NewsSubscription
from src.domains.news.preferences import effective_preferences


def owner_retention_days(owner: UUID | SQLColumnExpression[UUID]) -> ColumnElement[int]:
    """Read an override without a join that multiplies the authorized cohort."""
    configured = (
        select(NewsPreferences.retention_days)
        .where(NewsPreferences.user_id == owner)
        .correlate_except(NewsPreferences)
        .scalar_subquery()
    )
    return cast(func.coalesce(configured, effective_preferences(None).retention_days), Integer)


def source_retention_days(
    *, tombstones: bool = False, source_id: UUID | None = None
) -> ColumnElement[int]:
    """The longest subscriber horizon owns shared originals, even when collection is paused.

    Args:
        tombstones: Read the identities' horizon instead of the articles'.
        source_id: One source's horizon; by default, each article's own source (correlated).

    Returns:
        The horizon in days, the deployment's default when nobody subscribes.
    """
    defaults = effective_preferences(None)
    field = NewsPreferences.tombstone_days if tombstones else NewsPreferences.retention_days
    fallback = defaults.tombstone_days if tombstones else defaults.retention_days
    longest = (
        select(func.max(func.coalesce(field, fallback)))
        .select_from(NewsSubscription)
        .outerjoin(NewsPreferences, NewsPreferences.user_id == NewsSubscription.user_id)
        .where(
            NewsSubscription.source_id
            == (NewsArticle.source_id if source_id is None else source_id)
        )
    )
    if source_id is None:
        longest = longest.correlate(NewsArticle)
    return cast(func.coalesce(longest.scalar_subquery(), fallback), Integer)


def retention_cutoff(
    days: ColumnElement[int], *, now: datetime | None = None
) -> ColumnElement[datetime]:
    """A stable instant per SQL statement; explicit clocks serve deterministic sweeps and tests."""
    instant = (
        literal(now, type_=DateTime(timezone=True))
        if now is not None
        else func.statement_timestamp()
    )
    return instant - days * literal(timedelta(days=1), type_=Interval())


def live_article_for(
    owner: UUID | SQLColumnExpression[UUID], *, now: datetime | None = None
) -> ColumnElement[bool]:
    """An expired personal reading is refused immediately, independently of housekeeping lag."""
    return NewsArticle.expired_at.is_(None) & (
        NewsArticle.first_seen_at > retention_cutoff(owner_retention_days(owner), now=now)
    )
