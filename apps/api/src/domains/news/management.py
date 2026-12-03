"""Bounded owned settings lists; source counters aggregate the whole local corpus."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data
from src.domains.news.api_schemas import NewsSourceView, NewsTopicView
from src.domains.news.models import NewsArticle, NewsSource, NewsSubscription, NewsTopic
from src.domains.news.retention import live_article_for
from src.domains.news.schemas import NewsTopicRules
from src.domains.news.source_labels import source_label
from src.domains.users.active_reader import require_active_owner_read


async def read_sources(db: AsyncSession, owner: UUID) -> tuple[NewsSourceView, ...]:
    """One query for all source rows and counts; paused sources retain their evidence."""
    await require_active_owner_read(db, owner)
    counts = (
        select(NewsArticle.source_id, func.count().label("total"))
        .where(
            live_article_for(owner),
            NewsArticle.source_id.in_(
                select(NewsSubscription.source_id).where(NewsSubscription.user_id == owner)
            ),
        )
        .group_by(NewsArticle.source_id)
        .subquery()
    )
    rows = await db.execute(
        select(NewsSubscription, NewsSource, func.coalesce(counts.c.total, 0))
        .join(NewsSource, NewsSource.id == NewsSubscription.source_id)
        .outerjoin(counts, counts.c.source_id == NewsSource.id)
        .where(
            NewsSubscription.user_id == owner,
            (NewsSource.user_id == owner) | NewsSource.user_id.is_(None),
        )
        .order_by(NewsSubscription.created_at, NewsSubscription.id)
    )
    return tuple(
        NewsSourceView(
            id=sub.id,
            source_id=source.id,
            version=sub.version,
            label=source_label(sub.label_encrypted, source.url_encrypted, source.public_url),
            url=(
                decrypt_data(source.url_encrypted)
                if source.url_encrypted
                else source.public_url or ""
            ),
            kind=source.kind,
            paused=sub.paused,
            frequency_minutes=sub.frequency_minutes,
            state=source.state,
            last_attempt_at=source.last_attempt_at,
            last_success_at=source.last_success_at,
            retry_at=source.next_attempt_at,
            article_count=count,
            refresh_requested_at=source.manual_requested_at,
        )
        for sub, source, count in rows
    )


async def read_topic_views(db: AsyncSession, owner: UUID) -> tuple[NewsTopicView, ...]:
    """Decrypt only this account's bounded explicit topic records."""
    await require_active_owner_read(db, owner)
    rows = (
        await db.scalars(
            select(NewsTopic)
            .where(NewsTopic.user_id == owner)
            .order_by(NewsTopic.created_at, NewsTopic.id)
        )
    ).all()
    return tuple(topic_view(row) for row in rows)


def topic_view(row: NewsTopic) -> NewsTopicView:
    """Convert a service-authorized row without introducing a second rule parser."""
    return NewsTopicView(
        id=row.id,
        version=row.version,
        rules=NewsTopicRules.model_validate_json(decrypt_data(row.content_encrypted)),
    )
