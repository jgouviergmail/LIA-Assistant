"""Authorized passive reader of exact News revisions and retained copies."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_LABEL_POLICY
from src.core.security.utils import decrypt_data
from src.domains.news.article_states import NewsStateRepository
from src.domains.news.categories import NewsCategory, stored_categories
from src.domains.news.contracts import feed_evidence
from src.domains.news.errors import NewsError, refuse
from src.domains.news.labels.models import NewsLabel
from src.domains.news.library import NewsSavedRepository
from src.domains.news.models import NewsArticle, NewsSavedArticle, NewsSource, NewsSubscription
from src.domains.news.preferences import NewsPreferencesRepository, effective_preferences
from src.domains.news.read_schemas import NewsArticleView, NewsPreparationView
from src.domains.news.source_labels import source_label
from src.domains.news.sources.normalization import article_destination
from src.domains.news.translation.evidence import read_source
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsLocaleView,
    NewsReadContext,
    TranslationPart,
)
from src.domains.news.translation.service import find_translation, known_body


async def current_ref(db: AsyncSession, owner: UUID, identity: UUID) -> NewsContentRef:
    """Resolve only an owned current head; a removed subscription grants no residual authority."""
    revision = await db.scalar(
        select(NewsArticle.current_revision_id)
        .join(NewsSubscription, NewsSubscription.source_id == NewsArticle.source_id)
        .where(
            NewsArticle.id == identity,
            NewsSubscription.user_id == owner,
            NewsArticle.expired_at.is_(None),
        )
    )
    if revision is None:
        refuse(NewsError.NOT_FOUND, 404)
    return NewsContentRef(article_id=identity, revision_id=revision)


async def _attribution(
    db: AsyncSession, owner: UUID, ref: NewsContentRef
) -> tuple[str, UUID | None]:
    if ref.saved_id is not None:
        saved = await NewsSavedRepository(db).owned(owner, ref.saved_id)
        return source_label(saved.source_label_encrypted, None, None), saved.id
    subscription, source = (
        await db.execute(
            select(NewsSubscription, NewsSource)
            .join(NewsSource, NewsSource.id == NewsSubscription.source_id)
            .join(NewsArticle, NewsArticle.source_id == NewsSource.id)
            .where(NewsSubscription.user_id == owner, NewsArticle.id == ref.article_id)
        )
    ).one()
    saved_id = await db.scalar(
        select(NewsSavedArticle.id).where(
            NewsSavedArticle.user_id == owner, NewsSavedArticle.origin_article_id == ref.article_id
        )
    )
    return (
        source_label(subscription.label_encrypted, source.url_encrypted, source.public_url),
        saved_id,
    )


async def _label(
    db: AsyncSession, owner: UUID, ref: NewsContentRef
) -> tuple[tuple[NewsCategory, ...], bool | None]:
    """What this account's exact revision was judged to be; nothing for a kept copy."""
    if ref.revision_id is None:
        return (), None
    row = (
        await db.execute(
            select(NewsLabel.categories, NewsLabel.commercial).where(
                NewsLabel.user_id == owner,
                NewsLabel.revision_id == ref.revision_id,
                NewsLabel.policy == NEWS_LABEL_POLICY,
            )
        )
    ).one_or_none()
    if row is None:
        return (), None
    # An account that switched its categories off reads none, here as in its feed.
    preferences = effective_preferences(await NewsPreferencesRepository(db).read(owner))
    shown = stored_categories(row.categories) if preferences.categories_enabled else ()
    return shown, row.commercial


async def read_news_article(
    db: AsyncSession, context: NewsReadContext, ref: NewsContentRef
) -> NewsArticleView:
    """Return source attribution and admitted localized words without any model or publisher call."""
    source = await read_source(db, context, ref)
    illustration_source = await known_body(db, context, ref, source)
    views: dict[TranslationPart, NewsLocaleView | None] = {}
    preparations: dict[TranslationPart, NewsPreparationView] = {}
    for part in TranslationPart:
        row = await find_translation(db, context, ref, part)
        views[part] = (
            NewsLocaleView.model_validate_json(decrypt_data(row.view_encrypted))
            if row is not None and row.view_encrypted is not None
            else None
        )
        preparations[part] = NewsPreparationView(
            state=row.state if row else None,
            job_id=row.job_id if row else None,
            has_view=views[part] is not None,
        )
    attribution, saved_id = await _attribution(db, context.owner, ref)
    categories, commercial = await _label(db, context.owner, ref)
    state = (
        await NewsStateRepository(db).read(context.owner, ref.article_id)
        if ref.article_id is not None
        else None
    )
    return NewsArticleView(
        ref=ref,
        has_image=bool(illustration_source.images),
        metadata=views[TranslationPart.METADATA] or views[TranslationPart.BODY],
        body=views[TranslationPart.BODY],
        preparations=preparations,
        source_label=attribution,
        authors=source.authors,
        source_url=article_destination(source.url),
        source_language=source.source_language,
        published_at=source.published_at,
        modified_at=source.modified_at,
        # Unopened, the record holds what its feed gave, never the whole article.
        content_kind=(
            body.content_kind
            if (body := views[TranslationPart.BODY]) is not None
            else feed_evidence(source.content_kind)
        ),
        state_version=state.version if state else 0,
        is_read=state is not None and state.read_revision_id is not None,
        updated_since_read=state is not None
        and state.read_revision_id is not None
        and state.read_revision_id != ref.revision_id,
        saved_id=saved_id,
        categories=categories,
        commercial=commercial,
    )
