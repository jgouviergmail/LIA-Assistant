"""A kept article copies its admitted words and complete evidence within the same account."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data
from src.domains.news.contracts import NewsArticleRef, feed_evidence
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsCallPlan
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.schemas import TranslationPart, TranslationState


async def ready_copies(
    db: AsyncSession, owner: UUID, ref: NewsArticleRef
) -> Sequence[NewsTranslation]:
    """The caller already holds source authority and the account fence against publication."""
    return (
        await db.scalars(
            select(NewsTranslation)
            .where(
                NewsTranslation.user_id == owner,
                NewsTranslation.revision_id == ref.revision_id,
                NewsTranslation.state == TranslationState.READY,
            )
            .order_by(NewsTranslation.created_at, NewsTranslation.id)
        )
    ).all()


async def best_copy_evidence(
    db: AsyncSession,
    copies: Sequence[NewsTranslation],
    fallback: NewsStoredContent,
) -> NewsStoredContent:
    """Keep the acquired complete body when one was published, not only its original feed excerpt.

    Args:
        db: The session holding the account fence.
        copies: The article's ready locale projections.
        fallback: The feed's record, which never proves the whole article: a copy kept from it
            claims what a feed may (`contracts.feed_evidence`, ADR-402 amendment (s)).

    Returns:
        The source the published body was prepared from, else the feed's record.
    """
    feed_record = fallback.model_copy(update={"content_kind": feed_evidence(fallback.content_kind)})
    body = next((row for row in copies if row.part == TranslationPart.BODY), None)
    if body is None:
        return feed_record
    sealed = await db.scalar(select(NewsJob.plan_encrypted).where(NewsJob.id == body.job_id))
    if sealed is None:
        return feed_record
    publication = NewsCallPlan.model_validate_json(decrypt_data(sealed)).publication
    return publication.source if publication is not None else feed_record


def copy_locale_views(db: AsyncSession, copies: Sequence[NewsTranslation], saved_id: UUID) -> None:
    """Copy every admitted locale; the source revision can then disappear independently.

    The immutable paid job may be referenced by several copies in the SAME account.
    It is retained while a locale projection references it, and conveys no source
    access: every saved read authorizes the saved row first.
    """
    for row in copies:
        db.add(
            NewsTranslation(
                user_id=row.user_id,
                revision_id=None,
                saved_id=saved_id,
                job_id=row.job_id,
                language=row.language,
                part=row.part,
                policy=row.policy,
                state=TranslationState.READY,
                title_text=row.title_text,
                preview_text=row.preview_text,
                figures_to_check=list(row.figures_to_check),
                search_text=row.search_text,
                view_encrypted=row.view_encrypted,
            )
        )
