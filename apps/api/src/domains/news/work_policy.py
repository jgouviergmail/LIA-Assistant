"""One spending-consent predicate for admission, dispatch and eventual publication."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.access import news_enabled
from src.domains.news.errors import NewsError, refuse
from src.domains.news.job_state import NewsOperation, NewsWorkClass
from src.domains.news.models import NewsPreferences


async def work_allowed(
    db: AsyncSession, owner: UUID, operation: NewsOperation, work_class: NewsWorkClass
) -> bool:
    """An explicit interactive act does not require automatic collection to be enabled."""
    enrichment = operation not in (NewsOperation.TRANSLATE_METADATA, NewsOperation.TRANSLATE_BODY)
    if not await news_enabled(db, enrichment=enrichment):
        return False
    if work_class == NewsWorkClass.INTERACTIVE:
        return True
    preferences = await db.get(NewsPreferences, owner, populate_existing=True)
    if preferences is None or not preferences.enabled:
        return False
    if work_class == NewsWorkClass.AUTOMATIC:
        return operation == NewsOperation.TRANSLATE_METADATA
    return {
        NewsOperation.DIGEST: preferences.digest_enabled,
        NewsOperation.CLASSIFY: preferences.topics_enabled,
        NewsOperation.GROUP: preferences.grouping_enabled,
    }.get(operation, False)


async def enforce_work(
    db: AsyncSession, owner: UUID, operation: NewsOperation, work_class: NewsWorkClass
) -> None:
    """Refuse before any reservation or dispatch; readers may still return retained results."""
    if not await work_allowed(db, owner, operation, work_class):
        refuse(NewsError.DISABLED, 409)
