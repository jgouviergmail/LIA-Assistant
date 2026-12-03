"""Bounded SQL-only housekeeping; publication locks and saved copies keep their authority."""

from datetime import datetime

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_DB_BATCH_ROWS
from src.domains.news.events import arm_news_changed, arm_sources_changed
from src.domains.news.models import NewsArticle, NewsArticleRevision, NewsSource, NewsSourceCommand
from src.domains.news.ownership import lock_news_retention
from src.domains.news.retention import live_article_for, retention_cutoff, source_retention_days
from src.domains.news.translation.models import NewsTranslation


async def expire_articles(db: AsyncSession, *, now: datetime) -> int:
    """Erase one batch of expired evidence, leaving wordless publisher identities.

    Args:
        db: Caller-owned short transaction, committed before any network work.
        now: Aware observation instant. The expiry clock is first observation, not publication.

    Returns:
        Exact number expired in this bounded batch, not the remaining backlog.
    """
    if now.tzinfo is None:
        raise ValueError("An aware expiry instant is required")
    await lock_news_retention(db)
    rows = (
        await db.scalars(
            select(NewsArticle)
            .where(
                NewsArticle.expired_at.is_(None),
                NewsArticle.first_seen_at <= retention_cutoff(source_retention_days(), now=now),
            )
            .order_by(NewsArticle.id)
            .limit(NEWS_DB_BATCH_ROWS)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
    ).all()
    for row in rows:
        row.current_revision_id = None
        row.expired_at = now
    await db.flush()
    if rows:
        await db.execute(
            delete(NewsArticleRevision).where(
                NewsArticleRevision.article_id.in_([row.id for row in rows])
            )
        )
        await arm_sources_changed(db, tuple({row.source_id for row in rows}))
    return len(rows)


async def purge_tombstones(db: AsyncSession, *, now: datetime) -> int:
    """Forget a bounded batch only after expiry AND absence for the published horizon.

    Repeated evergreen entries refresh last_seen_at and never resurrect. A source with no
    successful read in that horizon cannot establish absence and keeps its tombstones.
    Once an absent identity's horizon expires, its later reappearance is a new observation.
    """
    if now.tzinfo is None:
        raise ValueError("An aware purge instant is required")
    await lock_news_retention(db)
    cutoff = retention_cutoff(source_retention_days(tombstones=True), now=now)
    ids = (
        await db.scalars(
            select(NewsArticle.id)
            .join(NewsSource, NewsSource.id == NewsArticle.source_id)
            .where(
                NewsArticle.expired_at <= cutoff,
                NewsArticle.last_seen_at <= cutoff,
                NewsSource.last_success_at > cutoff,
            )
            .order_by(NewsArticle.id)
            .limit(NEWS_DB_BATCH_ROWS)
            .with_for_update(skip_locked=True, of=NewsArticle)
        )
    ).all()
    if ids:
        await db.execute(delete(NewsArticle).where(NewsArticle.id.in_(ids)))
    return len(ids)


async def expire_personal_views(db: AsyncSession, *, now: datetime) -> int:
    """Erase unkept projections at their owner's horizon, even while shared originals remain.

    The article lock is the same fence as publication/saving; skip an in-flight reader.
    Saved projections have no revision reference and cannot enter this selection.
    """
    if now.tzinfo is None:
        raise ValueError("An aware expiry instant is required")
    await lock_news_retention(db)
    expired_views = (
        select(NewsTranslation.id)
        .join(NewsArticleRevision, NewsArticleRevision.id == NewsTranslation.revision_id)
        .where(
            NewsArticleRevision.article_id == NewsArticle.id,
            ~live_article_for(NewsTranslation.user_id, now=now),
        )
        .correlate(NewsArticle)
    )
    articles = tuple(
        (
            await db.scalars(
                select(NewsArticle.id)
                .where(exists(expired_views))
                .order_by(NewsArticle.id)
                .limit(NEWS_DB_BATCH_ROWS)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    if not articles:
        return 0
    expired = (
        select(NewsTranslation.id)
        .join(NewsArticleRevision, NewsArticleRevision.id == NewsTranslation.revision_id)
        .join(NewsArticle, NewsArticle.id == NewsArticleRevision.article_id)
        .where(NewsArticle.id.in_(articles), ~live_article_for(NewsTranslation.user_id, now=now))
        .order_by(NewsTranslation.id)
        .limit(NEWS_DB_BATCH_ROWS)
    )
    owners = tuple(
        (
            await db.scalars(
                delete(NewsTranslation)
                .where(NewsTranslation.id.in_(expired))
                .returning(NewsTranslation.user_id)
            )
        ).all()
    )
    for owner in set(owners):
        arm_news_changed(db, owner)
    return len(owners)


async def purge_source_commands(db: AsyncSession, *, now: datetime) -> int:
    """Expire bounded command receipts independently of collection being enabled."""
    if now.tzinfo is None:
        raise ValueError("An aware purge instant is required")
    ids = (
        await db.scalars(
            select(NewsSourceCommand.id)
            .where(NewsSourceCommand.expires_at <= now)
            .order_by(NewsSourceCommand.id)
            .limit(NEWS_DB_BATCH_ROWS)
            .with_for_update(skip_locked=True)
        )
    ).all()
    if ids:
        await db.execute(delete(NewsSourceCommand).where(NewsSourceCommand.id.in_(ids)))
    return len(ids)
