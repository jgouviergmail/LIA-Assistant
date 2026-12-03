"""Current immutable content authority shared by translation and article assistance."""

from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.i18n import normalize_language
from src.domains.news.errors import NewsError, refuse
from src.domains.news.models import NewsArticle, NewsArticleState, NewsSubscription
from src.domains.news.translation.evidence import read_source
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext
from src.domains.users.models import User


async def require_current_content(
    db: AsyncSession, owner: UUID, ref: NewsContentRef, *, language: str, automatic: bool
) -> None:
    """The caller holds the account fence; no withdrawn record or obsolete locale may spend."""
    current = await db.scalar(select(User.language).where(User.id == owner))
    if current is None or normalize_language(current) != language:
        refuse(NewsError.CONFLICT, 409)
    await read_source(db, NewsReadContext(owner, language), ref)
    if ref.article_id is not None:
        head = await db.scalar(
            select(NewsArticle.current_revision_id).where(
                NewsArticle.id == ref.article_id,
            )
        )
        if head != ref.revision_id:
            refuse(NewsError.CONFLICT, 409)
        if automatic:
            await _require_automatic_visibility(db, owner, ref.article_id)


async def _require_automatic_visibility(db: AsyncSession, owner: UUID, article: UUID) -> None:
    """A pause or hidden item cancels background preparation; explicit manual reading remains possible."""
    hidden = exists().where(
        NewsArticleState.user_id == owner,
        NewsArticleState.article_id == article,
        NewsArticleState.hidden.is_(True),
    )
    visible = (
        select(NewsSubscription.id)
        .join(NewsArticle, NewsArticle.source_id == NewsSubscription.source_id)
        .where(
            NewsSubscription.user_id == owner,
            NewsSubscription.paused.is_(False),
            NewsArticle.id == article,
            ~hidden,
        )
    )
    if not await db.scalar(select(exists(visible))):
        refuse(NewsError.CONFLICT, 409)
