"""Explicit encrypted topic rules with owner-serialized limits and versioned writes."""

from uuid import UUID, uuid5

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.models import NewsSubscription, NewsTopic
from src.domains.news.ownership import lock_news_owner
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.schemas import NewsTopicRules
from src.domains.users.active_reader import require_active_owner_read


class NewsTopicsRepository(BaseRepository[NewsTopic]):
    """Topic identity belongs to the account, not to an inferred interest label."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsTopic)

    async def owned(self, owner: UUID, identity: UUID) -> NewsTopic:
        """Read fresh ownership and version after an account lock wait."""
        row = await self.db.scalar(
            select(NewsTopic)
            .where(NewsTopic.id == identity, NewsTopic.user_id == owner)
            .execution_options(populate_existing=True)
        )
        check_resource_ownership_by_user_id(row, owner, "news_topic", hide_existence=True)
        if row is None:
            refuse(NewsError.NOT_FOUND, 404)
        return row


class NewsTopicsService:
    """The only topic writer; does not consult the memory, journal or learned-interest systems."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = NewsTopicsRepository(db)

    async def read_topic(self, owner: UUID, identity: UUID) -> NewsTopicRules:
        """Return the owner's literal selection rules."""
        await require_active_owner_read(self.db, owner)
        row = await self.repository.owned(owner, identity)
        return NewsTopicRules.model_validate_json(decrypt_data(row.content_encrypted))

    async def save_topic(
        self,
        owner: UUID,
        rules: NewsTopicRules,
        *,
        expected_version: int,
        topic_id: UUID | None = None,
        creation_command: UUID | None = None,
    ) -> NewsTopic:
        """Compare versions and validate every selected subscription before writing rules."""
        await lock_news_owner(self.db, owner)
        creation_id = uuid5(owner, str(creation_command)) if creation_command is not None else None
        if creation_id is not None:
            replay = await self._creation_replay(owner, creation_id, rules, expected_version)
            if replay is not None:
                return replay
        await self._owned_sources(owner, rules.subscription_ids)
        row = await self.repository.owned(owner, topic_id) if topic_id is not None else None
        current = row.version if row is not None else 0
        if expected_version != current:
            refuse(NewsError.CONFLICT, 409)
        if row is None:
            count = await self.db.scalar(
                select(func.count()).select_from(NewsTopic).where(NewsTopic.user_id == owner)
            )
            preferences = await NewsPreferencesService(self.db).read_preferences(owner)
            if (count or 0) >= preferences.topics_max:
                refuse(NewsError.TOPICS_LIMIT, 409)
            row = NewsTopic(user_id=owner)
            if creation_id is not None:
                row.id = creation_id
            self.db.add(row)
        row.version = current + 1
        row.content_encrypted = encrypt_data(rules.model_dump_json())
        await self.db.flush()
        arm_news_changed(self.db, owner)
        return row

    async def _creation_replay(
        self, owner: UUID, identity: UUID, rules: NewsTopicRules, expected_version: int
    ) -> NewsTopic | None:
        """An extant create is replayed only verbatim; it cannot overwrite a subsequent edit."""
        if expected_version != 0:
            refuse(NewsError.CONFLICT, 409)
        row = await self.db.get(NewsTopic, identity, populate_existing=True)
        if row is None:
            return None
        check_resource_ownership_by_user_id(row, owner, "news_topic", hide_existence=True)
        if (
            row.version != 1
            or NewsTopicRules.model_validate_json(decrypt_data(row.content_encrypted)) != rules
        ):
            refuse(NewsError.CONFLICT, 409)
        return row

    async def _owned_sources(self, owner: UUID, identities: tuple[UUID, ...]) -> None:
        """Every selector must name this account's subscription, never a foreign source."""
        owned = set(
            (
                await self.db.scalars(
                    select(NewsSubscription.id).where(
                        NewsSubscription.user_id == owner, NewsSubscription.id.in_(identities)
                    )
                )
            ).all()
        )
        if owned != set(identities):
            refuse(NewsError.NOT_FOUND, 404)

    async def delete_topic(self, owner: UUID, identity: UUID, *, expected_version: int) -> None:
        """A stale delete cannot erase a newer edit."""
        await lock_news_owner(self.db, owner)
        row = await self.repository.owned(owner, identity)
        if row.version != expected_version:
            refuse(NewsError.CONFLICT, 409)
        await self.db.delete(row)
        await self.db.flush()
        arm_news_changed(self.db, owner)
