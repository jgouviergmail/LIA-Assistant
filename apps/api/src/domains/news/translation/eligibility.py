"""Revalidate immutable translation authority at the last committed dispatch boundary."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.content_authority import require_current_content
from src.domains.news.job_state import NewsWorkClass
from src.domains.news.translation.schemas import TranslationPublication


async def require_translation_evidence(
    db: AsyncSession, owner: UUID, publication: TranslationPublication, work_class: NewsWorkClass
) -> None:
    """No withdrawn record or obsolete locale may spend; caller owns the account fence."""
    await require_current_content(
        db,
        owner,
        publication.ref,
        language=publication.language,
        automatic=work_class != NewsWorkClass.INTERACTIVE,
    )
