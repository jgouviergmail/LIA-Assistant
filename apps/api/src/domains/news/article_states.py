"""Versioned owner choices about immutable News references."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.models import NewsArticleState
from src.domains.news.ownership import lock_news_owner
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsReadPatch


class NewsStateRepository(BaseRepository[NewsArticleState]):
    """Absent state means unread and visible; reading it does not persist defaults."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsArticleState)

    async def read(self, owner: UUID, article: UUID) -> NewsArticleState | None:
        """Return the fresh owner row after the caller has authorized its reference."""
        row: NewsArticleState | None = await self.db.scalar(
            select(NewsArticleState)
            .where(NewsArticleState.user_id == owner, NewsArticleState.article_id == article)
            .execution_options(populate_existing=True)
        )
        return row


class NewsReading:
    """A revision correction never silently marks its replacement read."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = NewsStateRepository(db)
        self.articles = NewsRepository(db)

    async def read_state(self, owner: UUID, reference: NewsArticleRef) -> NewsArticleState | None:
        """Authorize before reading; foreign and unavailable references remain private."""
        await self.articles.authorize_article(owner, reference)
        return await self.repository.read(owner, reference.article_id)

    async def set_state(
        self, owner: UUID, reference: NewsArticleRef, patch: NewsReadPatch, *, expected_version: int
    ) -> NewsArticleState:
        """CAS the explicit fields, serialized with subscription and account deletion."""
        await lock_news_owner(self.db, owner)
        await self.articles.authorize_article(owner, reference, lock_content=True)
        row = await self.repository.read(owner, reference.article_id)
        if expected_version != (row.version if row is not None else 0):
            refuse(NewsError.CONFLICT, 409)
        if row is None:
            row = NewsArticleState(user_id=owner, article_id=reference.article_id, version=0)
            self.db.add(row)
        if "read" in patch.model_fields_set:
            row.read_revision_id = reference.revision_id if patch.read else None
        if "hidden" in patch.model_fields_set:
            row.hidden = patch.hidden
        row.version += 1
        await self.db.flush()
        arm_news_changed(self.db, owner)
        return row
