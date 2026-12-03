"""Short account fences and private resource ownership, shared by News writers."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_OWNER_LOCK_SCOPE, NEWS_RETENTION_LOCK_SCOPE
from src.domains.users.active_reader import require_active_owner_read
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock


async def lock_news_retention(db: AsyncSession) -> None:
    """Serialize short horizon edits and cleanup before any account/content fence."""
    await hold_owner_lock(db, NEWS_RETENTION_LOCK_SCOPE, INSTANCE_OWNER)


async def lock_news_owner(db: AsyncSession, owner: UUID) -> None:
    """Fence account deletion, then serialize bounded writes until caller commit/rollback."""
    await require_active_owner_read(db, owner)
    await hold_owner_lock(db, NEWS_OWNER_LOCK_SCOPE, owner)
