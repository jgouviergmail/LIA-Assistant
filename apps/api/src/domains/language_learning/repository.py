"""Owner-fenced access to the learning store; no network wait inside a transaction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import LANGUAGE_LEARNING_LOCK_SCOPE
from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.language_learning.errors import refuse
from src.domains.language_learning.models import LanguageLearner
from src.domains.system_settings.fence import lock_setting
from src.domains.system_settings.models import SystemSettingKey
from src.domains.users.models import User
from src.infrastructure.database.owner_lock import hold_owner_lock


async def lock_learner(db: AsyncSession, owner: UUID, *, new_act: bool = False) -> datetime:
    """Fence the account and the owner's learning store, then read the database clock.

    Args:
        db: Caller-owned short transaction.
        owner: Authenticated account.
        new_act: Whether the operation needs the Language Quarter capability on;
            reads and deletions never do.

    Returns:
        The database instant sampled after every lock.
    """
    if new_act:
        await lock_setting(db, SystemSettingKey.CAPABILITY_LANGUAGE_QUARTER_ENABLED)
        await require_capability_fresh(db, PlatformCapability.LANGUAGE_QUARTER)
    account = await db.scalar(
        select(User)
        .where(User.id == owner)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if account is None or not account.is_active or account.is_deleted:
        refuse("language_learner_unavailable", 404)
    await hold_owner_lock(db, LANGUAGE_LEARNING_LOCK_SCOPE, owner)
    now: datetime = (await db.execute(select(func.clock_timestamp()))).scalar_one()
    return now


class LearnerRepository(BaseRepository[LanguageLearner]):
    """Profiles of one account; another account's profile does not exist for it."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, LanguageLearner)

    async def of(self, owner: UUID) -> list[LanguageLearner]:
        """Every profile of the account, the most recently practised first."""
        rows = await self.db.scalars(
            select(LanguageLearner)
            .where(LanguageLearner.user_id == owner)
            .order_by(
                LanguageLearner.practised_at.desc().nulls_last(),
                LanguageLearner.created_at.desc(),
                LanguageLearner.id,
            )
        )
        return list(rows)

    async def find(self, owner: UUID, language: str) -> LanguageLearner | None:
        """The account's profile for one language, or None when it has none yet."""
        row: LanguageLearner | None = await self.db.scalar(
            select(LanguageLearner)
            .where(LanguageLearner.user_id == owner, LanguageLearner.language == language)
            .execution_options(populate_existing=True)
        )
        return row

    async def owned(self, owner: UUID, language: str) -> LanguageLearner:
        """The account's profile for one language; another account's does not exist."""
        row = await self.find(owner, language)
        if row is None:
            refuse("language_learner_unavailable", 404)
        check_resource_ownership_by_user_id(row, owner, "language_learner", hide_existence=True)
        return row
