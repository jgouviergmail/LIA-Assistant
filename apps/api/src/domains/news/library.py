"""Kept News copies have their own authority, evidence and storage budget."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.content import open_content, seal_content
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.models import NewsArticle, NewsSavedArticle, NewsSource, NewsSubscription
from src.domains.news.ownership import lock_news_owner
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.source_labels import source_label
from src.domains.news.sources.normalization import article_destination
from src.domains.news.translation.saved_copy import (
    best_copy_evidence,
    copy_locale_views,
    ready_copies,
)
from src.domains.users.active_reader import require_active_owner_read


class NewsSavedRepository(BaseRepository[NewsSavedArticle]):
    """Saved records are always addressed under their own owner, never an origin URL."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsSavedArticle)

    async def owned(self, owner: UUID, identity: UUID) -> NewsSavedArticle:
        """Read an authorized copy even if the original source no longer exists."""
        row = await self.db.scalar(
            select(NewsSavedArticle).where(
                NewsSavedArticle.id == identity, NewsSavedArticle.user_id == owner
            )
        )
        check_resource_ownership_by_user_id(row, owner, "news_saved_article", hide_existence=True)
        if row is None:
            refuse(NewsError.NOT_FOUND, 404)
        return row


class NewsLibrary:
    """Save under the account fence and a parent-row share lock against concurrent purge."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = NewsSavedRepository(db)
        self.articles = NewsRepository(db)

    async def save_article(self, owner: UUID, reference: NewsArticleRef) -> NewsSavedArticle:
        """An idempotent save never silently replaces an existing copy with a correction."""
        await lock_news_owner(self.db, owner)
        existing = await self.db.scalar(
            select(NewsSavedArticle).where(
                NewsSavedArticle.user_id == owner,
                NewsSavedArticle.origin_article_id == reference.article_id,
            )
        )
        if existing is not None:
            return existing
        # Ownership and the parent's share lock are acquired in the SAME statement.
        content = await self.articles.read_article(owner, reference, lock_content=True)
        copies = await ready_copies(self.db, owner, reference)
        content = await best_copy_evidence(self.db, copies, content)
        size = len(content.model_dump_json().encode()) + sum(
            len(decrypt_data(row.view_encrypted).encode())
            for row in copies
            if row.view_encrypted is not None
        )
        count, held = (
            await self.db.execute(
                select(
                    func.count(NewsSavedArticle.id),
                    func.coalesce(func.sum(NewsSavedArticle.stored_bytes), 0),
                ).where(NewsSavedArticle.user_id == owner)
            )
        ).one()
        if count >= settings.news_saved_max or held + size > settings.news_saved_max_bytes:
            refuse(NewsError.SAVED_LIMIT, 409)
        copy = NewsSavedArticle(
            user_id=owner,
            origin_article_id=reference.article_id,
            origin_revision_id=reference.revision_id,
            source_language=content.source_language,
            content_kind=content.content_kind,
            published_at=content.published_at,
            content_encrypted=seal_content(content),
            has_image=bool(content.images),
            has_source=article_destination(content.url) is not None,
            stored_bytes=size,
        )
        subscription, source = (
            await self.db.execute(
                select(NewsSubscription, NewsSource)
                .join(NewsSource, NewsSource.id == NewsSubscription.source_id)
                .join(NewsArticle, NewsArticle.source_id == NewsSource.id)
                .where(NewsSubscription.user_id == owner, NewsArticle.id == reference.article_id)
            )
        ).one()
        copy.origin_subscription_id = subscription.id
        copy.source_label_encrypted = encrypt_data(
            source_label(subscription.label_encrypted, source.url_encrypted, source.public_url)
        )
        self.db.add(copy)
        await self.db.flush()
        copy_locale_views(self.db, copies, copy.id)
        await self.db.flush()
        arm_news_changed(self.db, owner)
        return copy

    async def read_saved(self, owner: UUID, identity: UUID) -> NewsStoredContent:
        """Read source evidence; the locale projection remains a separate translation contract."""
        await require_active_owner_read(self.db, owner)
        return open_content((await self.repository.owned(owner, identity)).content_encrypted)

    async def delete_saved(self, owner: UUID, identity: UUID) -> None:
        """Delete one owned copy without affecting its original source or other copies."""
        await lock_news_owner(self.db, owner)
        await self.db.delete(await self.repository.owned(owner, identity))
        await self.db.flush()
        arm_news_changed(self.db, owner)
