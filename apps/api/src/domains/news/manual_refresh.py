"""An explicit refresh leaves a durable marker on the existing source, never a second queue."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_COMMAND_RETENTION_DAYS
from src.domains.news.access import news_enabled
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.models import NewsSource, NewsSourceCommand
from src.domains.news.ownership import lock_news_owner
from src.domains.news.sources.normalization import content_digest
from src.domains.news.sources_service import NewsSourcesRepository


async def request_refresh(
    db: AsyncSession, owner: UUID, subscription_id: UUID, *, command_id: UUID, now: datetime
) -> None:
    """Queue at most one pending reading, respecting source backpressure and exact command replay.

    The ordinary source claim owns the work. Cancellation or an expired HTTP claim
    leaves this marker due; a successfully settled attempt consumes only its own
    captured marker. No financial/model work is implied by a refresh request.
    """
    await lock_news_owner(db, owner)
    subscription = await NewsSourcesRepository(db).subscription(owner, subscription_id)
    fingerprint = content_digest({"refresh": str(subscription_id)})
    previous = await db.scalar(
        select(NewsSourceCommand).where(
            NewsSourceCommand.user_id == owner, NewsSourceCommand.command_id == command_id
        )
    )
    if previous is not None:
        if previous.fingerprint != fingerprint:
            refuse(NewsError.CONFLICT, 409)
        if previous.expires_at <= now:
            refuse(NewsError.NOT_FOUND, 410)
        return
    if not await news_enabled(db):
        refuse(NewsError.DISABLED, 409)
    source = await db.scalar(
        select(NewsSource).where(NewsSource.id == subscription.source_id).with_for_update()
    )
    if source is None or source.user_id not in (None, owner):
        refuse(NewsError.NOT_FOUND, 404)
    if source.manual_requested_at is None or source.manual_requested_by is None:
        source.manual_requested_at, source.manual_requested_by = now, owner
    db.add(
        NewsSourceCommand(
            user_id=owner,
            command_id=command_id,
            fingerprint=fingerprint,
            subscription_id=subscription_id,
            expires_at=now + timedelta(days=NEWS_COMMAND_RETENTION_DAYS),
        )
    )
    await db.flush()
    arm_news_changed(db, owner)
