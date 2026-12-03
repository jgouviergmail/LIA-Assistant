"""Live account, language, source and immutable revision checks for passive tool reads."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.i18n import normalize_language
from src.domains.news.errors import NewsError, refuse
from src.domains.news.models import NewsSavedArticle
from src.domains.news.repository import NewsRepository
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext
from src.domains.users.active_reader import require_active_owner_read
from src.domains.users.models import User


async def require_language(db: AsyncSession, context: NewsReadContext) -> None:
    """A restored turn cannot serve words in an obsolete account language."""
    await require_active_owner_read(db, context.owner)
    language = await db.scalar(select(User.language).where(User.id == context.owner))
    if language is None or normalize_language(language) != context.language:
        refuse(NewsError.CONFLICT, 409)


async def require_references(
    db: AsyncSession, context: NewsReadContext, references: Sequence[NewsContentRef]
) -> None:
    """Check every reference with at most two set queries; paused sources remain readable."""
    await require_language(db, context)
    articles = {
        (ref.article_id, ref.revision_id)
        for ref in references
        if ref.article_id is not None and ref.revision_id is not None
    }
    if await NewsRepository(db).current_owned_refs(context.owner, articles) != articles:
        refuse(NewsError.NOT_FOUND, 404)
    saved: set[UUID] = {ref.saved_id for ref in references if ref.saved_id is not None}
    if saved:
        owned = set(
            await db.scalars(
                select(NewsSavedArticle.id).where(
                    NewsSavedArticle.user_id == context.owner, NewsSavedArticle.id.in_(saved)
                )
            )
        )
        if owned != saved:
            refuse(NewsError.NOT_FOUND, 404)
