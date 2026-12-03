"""Account-fenced logical UTF-8 storage accounting for kept source evidence and locale views."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.news.models import NewsSavedArticle


async def reserve_saved_view(db: AsyncSession, owner: UUID, saved_id: UUID, size: int) -> bool:
    """Add a complete locale view only when the saved library has room; caller owns its fence."""
    saved = await db.scalar(
        select(NewsSavedArticle)
        .where(
            NewsSavedArticle.id == saved_id,
            NewsSavedArticle.user_id == owner,
        )
        .with_for_update()
    )
    if saved is None:
        return False
    held = await db.scalar(
        select(func.coalesce(func.sum(NewsSavedArticle.stored_bytes), 0)).where(
            NewsSavedArticle.user_id == owner,
        )
    )
    if held is None or held + size > settings.news_saved_max_bytes:
        return False
    saved.stored_bytes += size
    return True
