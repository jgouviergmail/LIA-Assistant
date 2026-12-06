"""Versioned owner choices about immutable News references."""

from datetime import datetime
from uuid import UUID

import structlog
from sqlalchemy import Uuid, false, func, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.models import NewsArticle, NewsArticleState, NewsSource, NewsSubscription
from src.domains.news.ownership import lock_news_owner
from src.domains.news.repository import NewsRepository
from src.domains.news.retention import live_article_for
from src.domains.news.schemas import NewsReadPatch

logger = structlog.get_logger(__name__)

#: The columns a mark-all writes, in the order its selection yields them.
_MARKED_COLUMNS = (
    "id",
    "user_id",
    "article_id",
    "read_revision_id",
    "hidden",
    "version",
    "created_at",
    "updated_at",
)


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

    async def mark_all_read(self, owner: UUID, *, now: datetime) -> int:
        """Mark every article the person's feed lists read, at the revision it shows now.

        One explicit command (the page's « mark all read », owner request 2026-12-05), written
        in ONE statement: what the feed lists — the live articles of the person's subscriptions,
        hidden ones included — first seen up to ``now``. An article that arrives later stays
        unread; one already read at its current revision is left as it stands, its version
        unchanged; a correction read in an older revision is read in its current one. Every
        changed state moves its version, so a reader holding the former one is refused (CAS).
        Serialized with subscription and account deletion; announced once committed.

        Args:
            owner: The person.
            now: The instant the command was given (aware UTC).

        Returns:
            How many articles changed state.
        """
        await lock_news_owner(self.db, owner)
        listed = (
            select(
                func.gen_random_uuid(),
                literal(owner, Uuid()),
                NewsArticle.id,
                NewsArticle.current_revision_id,
                false(),
                literal(1),
                func.now(),
                func.now(),
            )
            .select_from(NewsArticle)
            .join(
                NewsSubscription,
                (NewsSubscription.source_id == NewsArticle.source_id)
                & (NewsSubscription.user_id == owner),
            )
            .join(NewsSource, NewsSource.id == NewsSubscription.source_id)
            .where(
                live_article_for(owner, now=now),
                NewsArticle.first_seen_at <= now,
                (NewsSource.user_id == owner) | NewsSource.user_id.is_(None),
            )
        )
        insert = pg_insert(NewsArticleState).from_select(list(_MARKED_COLUMNS), listed)
        statement = insert.on_conflict_do_update(
            constraint="uq_news_article_state",
            set_={
                "read_revision_id": insert.excluded.read_revision_id,
                "version": NewsArticleState.version + 1,
                "updated_at": func.now(),
            },
            # Already read where it stands: no write, and no version a reader would lose.
            where=NewsArticleState.read_revision_id.is_distinct_from(
                insert.excluded.read_revision_id
            ),
        ).returning(NewsArticleState.id)
        marked = len((await self.db.execute(statement)).all())
        if marked:
            arm_news_changed(self.db, owner)
        logger.info("news_marked_all_read", user_id=str(owner), marked=marked)
        return marked
