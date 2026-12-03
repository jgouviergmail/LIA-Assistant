"""Versioned preferences; reading defaults never creates a row or triggers work."""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.repository import BaseRepository
from src.domains.news.categories import stored_categories
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.models import NewsPreferences, NewsSource
from src.domains.news.ownership import lock_news_owner, lock_news_retention
from src.domains.news.schemas import NewsPreferencesPatch, NewsPreferencesView
from src.domains.users.active_reader import require_active_owner_read


def effective_preferences(row: NewsPreferences | None) -> NewsPreferencesView:
    """Resolve legacy NULL overrides once; a zero allowance is an explicit choice."""
    if row is None:
        return NewsPreferencesView(version=0, frequency_minutes=settings.news_refresh_minutes)
    return NewsPreferencesView(
        enabled=row.enabled,
        frequency_minutes=row.frequency_minutes,
        digest_enabled=row.digest_enabled,
        topics_enabled=row.topics_enabled,
        grouping_enabled=row.grouping_enabled,
        categories_enabled=row.categories_enabled,
        curation_enabled=row.curation_enabled,
        favourite_categories=stored_categories(row.favourite_categories),
        version=row.version,
        topics_max=row.topics_max if row.topics_max is not None else settings.news_topics_max,
        retention_days=(
            row.retention_days if row.retention_days is not None else settings.news_retention_days
        ),
        tombstone_days=(
            row.tombstone_days if row.tombstone_days is not None else settings.news_tombstone_days
        ),
        sweep_seconds=(
            row.sweep_seconds if row.sweep_seconds is not None else settings.news_sweep_seconds
        ),
        account_daily_eur=(
            row.account_daily_eur
            if row.account_daily_eur is not None
            else settings.news_account_daily_eur
        ),
    )


class NewsPreferencesRepository(BaseRepository[NewsPreferences]):
    """A fresh read must not reuse a session's stale preference object after a lock wait."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsPreferences)

    async def read(self, owner: UUID) -> NewsPreferences | None:
        """Read the current version without creating a default record."""
        row: NewsPreferences | None = await self.db.scalar(
            select(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .execution_options(populate_existing=True)
        )
        return row


class NewsPreferencesService:
    """Persist only the explicit patch after comparing the expected version."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = NewsPreferencesRepository(db)

    async def read_preferences(self, owner: UUID) -> NewsPreferencesView:
        """Return defaults or the account's stored preferences; never schedule from a GET."""
        await require_active_owner_read(self.db, owner)
        row = await self.repository.read(owner)
        return effective_preferences(row)

    async def save_preferences(
        self, owner: UUID, patch: NewsPreferencesPatch, *, expected_version: int
    ) -> NewsPreferencesView:
        """Apply one CAS edit atomically; the caller owns commit and post-commit invalidation."""
        if patch.model_fields_set & {"retention_days", "tombstone_days"}:
            await lock_news_retention(self.db)
        await lock_news_owner(self.db, owner)
        row = await self.repository.read(owner)
        version = row.version if row is not None else 0
        if expected_version != version:
            refuse(NewsError.CONFLICT, 409)
        was_enabled = row is not None and row.enabled
        if row is None:
            row = NewsPreferences(user_id=owner, frequency_minutes=settings.news_refresh_minutes)
            self.db.add(row)
        for field in patch.model_fields_set:
            value = getattr(patch, field)
            if field == "favourite_categories":
                # The column holds plain strings, the declared values and nothing else.
                value = [category.value for category in value]
            setattr(row, field, value)
        if was_enabled and not row.enabled:
            await self.db.execute(
                update(NewsSource)
                .where(NewsSource.user_id == owner)
                .values(generation=NewsSource.generation + 1, claim_token=None, claimed_at=None)
            )
        row.version = version + 1
        await self.db.flush()
        arm_news_changed(self.db, owner)
        return effective_preferences(row)
