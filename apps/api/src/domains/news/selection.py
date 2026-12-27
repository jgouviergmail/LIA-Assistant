"""Authorized local cohorts; one locale row per article, with no source-word fallback."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    SQLColumnExpression,
    String,
    case,
    false,
    func,
    literal,
    select,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql import ColumnElement
from sqlalchemy.sql.selectable import CTE, LateralFromClause

from src.core.constants import NEWS_CATEGORY_MAX_CHARS, NEWS_LABEL_POLICY, NEWS_TRANSLATION_POLICY
from src.domains.news.contracts import NewsContentKind, feed_evidence
from src.domains.news.labels.models import NewsLabel
from src.domains.news.models import (
    NewsArticle,
    NewsArticleRevision,
    NewsArticleState,
    NewsSavedArticle,
    NewsSource,
    NewsSubscription,
)
from src.domains.news.retention import live_article_for
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.retry_policy import final_refusal
from src.domains.news.translation.schemas import TranslationPart


def _locale(
    owner: UUID,
    language: str,
    reference: SQLColumnExpression[UUID] | SQLColumnExpression[UUID | None],
    *,
    saved: bool,
) -> LateralFromClause:
    """Prefer admitted metadata; a complete body can supply its title/preview without new work."""
    key = NewsTranslation.saved_id if saved else NewsTranslation.revision_id
    return (
        select(NewsTranslation)
        .where(
            NewsTranslation.user_id == owner,
            key == reference,
            NewsTranslation.language == language,
            NewsTranslation.policy == NEWS_TRANSLATION_POLICY,
        )
        .order_by(
            NewsTranslation.view_encrypted.is_not(None).desc(),
            (NewsTranslation.part == TranslationPart.METADATA).desc(),
            NewsTranslation.updated_at.desc(),
            NewsTranslation.id,
        )
        .limit(1)
        .lateral("locale")
    )


def _shown_picture(
    owner: UUID,
    declared: SQLColumnExpression[bool | None],
    reference: SQLColumnExpression[UUID] | SQLColumnExpression[UUID | None],
    *,
    saved: bool,
) -> ColumnElement[bool | None]:
    """The card's picture flag gives the reader's answer, the image door's.

    An article whose whole text was read from its publisher's page may show a picture its
    feed did not declare (`known_body`). Those pictures are not indexed, so the flag is
    unknown (null) there, and the image door decides, as it does for an older record.
    """
    key = NewsTranslation.saved_id if saved else NewsTranslation.revision_id
    text_read = (
        select(NewsTranslation.id)
        .where(
            NewsTranslation.user_id == owner,
            key == reference,
            NewsTranslation.part == TranslationPart.BODY,
        )
        .exists()
    )
    return case(
        (declared.is_(True), true()),
        (text_read, literal(None, Boolean())),
        else_=declared,
    )


def _availability(locale: LateralFromClause) -> ColumnElement[str]:
    """Ready, pending (none yet, in work, or a refusal offered again) or unavailable.

    Unavailable is a refusal nothing will offer again by itself (`retry_policy`): only the
    person's retry, from the article.
    """
    return case(
        (locale.c.view_encrypted.is_not(None), "ready"),
        (final_refusal(locale.c.state, locale.c.retry_at, locale.c.rules_version), "unavailable"),
        else_="pending",
    )


def _feed_evidence(
    column: InstrumentedAttribute[NewsContentKind],
) -> ColumnElement[NewsContentKind]:
    """`contracts.feed_evidence` in SQL, derived from it member by member, in the column's type.

    A revision's record is what its feed gave; a kept copy's says what it holds (its page, when
    read before it was kept: `translation/saved_copy.best_copy_evidence`) and is read as stored.
    """
    return case(
        *(
            (column == member, literal(feed_evidence(member), column.type))
            for member in NewsContentKind
            if feed_evidence(member) != member
        ),
        else_=column,
    )


def feed_cohort(owner: UUID, language: str, as_of: datetime, *, now: datetime) -> CTE:
    """All authorized pre-snapshot heads, including hidden rows for cursor invalidation."""
    locale = _locale(owner, language, NewsArticle.current_revision_id, saved=False)
    return (
        select(
            NewsArticle.id.label("id"),
            NewsArticle.id.label("article_id"),
            NewsArticle.current_revision_id.label("revision_id"),
            NewsSavedArticle.id.label("saved_id"),
            NewsSubscription.id.label("subscription_id"),
            NewsSubscription.version.label("source_version"),
            NewsSubscription.label_encrypted.label("label_encrypted"),
            NewsSource.url_encrypted,
            NewsSource.public_url,
            NewsArticle.first_seen_at,
            NewsArticleRevision.published_at,
            NewsArticleRevision.source_language,
            _feed_evidence(NewsArticleRevision.content_kind).label("content_kind"),
            _shown_picture(
                owner, NewsArticleRevision.has_image, NewsArticle.current_revision_id, saved=False
            ).label("has_image"),
            NewsArticleRevision.has_source,
            func.coalesce(NewsArticleRevision.published_at, NewsArticle.first_seen_at).label(
                "order_at"
            ),
            NewsArticleState.read_revision_id.is_not(None).label("is_read"),
            func.coalesce(NewsArticleState.hidden, false()).label("hidden"),
            func.coalesce(NewsArticleState.version, 0).label("state_version"),
            (
                NewsArticleState.read_revision_id.is_not(None)
                & (NewsArticleState.read_revision_id != NewsArticle.current_revision_id)
            ).label("updated_since_read"),
            locale.c.title_text.label("title"),
            locale.c.preview_text.label("preview"),
            locale.c.figures_to_check,
            locale.c.search_text,
            locale.c.updated_at.label("locale_version"),
            _availability(locale).label("translation"),
            # NULL until this account's article is judged under the current conditions.
            NewsLabel.categories.label("categories"),
            NewsLabel.commercial.label("commercial"),
            NewsLabel.updated_at.label("label_version"),
        )
        .select_from(NewsArticle)
        .join(NewsArticleRevision, NewsArticleRevision.id == NewsArticle.current_revision_id)
        .join(
            NewsSubscription,
            (NewsSubscription.source_id == NewsArticle.source_id)
            & (NewsSubscription.user_id == owner),
        )
        .join(NewsSource, NewsSource.id == NewsSubscription.source_id)
        .outerjoin(
            NewsArticleState,
            (NewsArticleState.article_id == NewsArticle.id) & (NewsArticleState.user_id == owner),
        )
        .outerjoin(
            NewsSavedArticle,
            (NewsSavedArticle.origin_article_id == NewsArticle.id)
            & (NewsSavedArticle.user_id == owner),
        )
        .outerjoin(locale, true())
        .outerjoin(
            NewsLabel,
            (NewsLabel.user_id == owner)
            & (NewsLabel.revision_id == NewsArticle.current_revision_id)
            & (NewsLabel.policy == NEWS_LABEL_POLICY),
        )
        .where(
            live_article_for(owner, now=now),
            NewsArticle.first_seen_at <= as_of,
            (NewsSource.user_id == owner) | NewsSource.user_id.is_(None),
        )
        .cte("news_cohort")
    )


def saved_cohort(owner: UUID, language: str, as_of: datetime) -> CTE:
    """A saved copy's provenance is not a join to the source whose deletion it outlives."""
    locale = _locale(owner, language, NewsSavedArticle.id, saved=True)
    return (
        select(
            NewsSavedArticle.id,
            NewsSavedArticle.origin_article_id.label("article_id"),
            NewsSavedArticle.origin_revision_id.label("revision_id"),
            NewsSavedArticle.id.label("saved_id"),
            NewsSavedArticle.origin_subscription_id.label("subscription_id"),
            literal(0).label("source_version"),
            NewsSavedArticle.source_label_encrypted.label("label_encrypted"),
            literal(None, String()).label("url_encrypted"),
            literal(None, String()).label("public_url"),
            NewsSavedArticle.created_at.label("first_seen_at"),
            NewsSavedArticle.published_at,
            NewsSavedArticle.source_language,
            NewsSavedArticle.content_kind,
            _shown_picture(
                owner, NewsSavedArticle.has_image, NewsSavedArticle.id, saved=True
            ).label("has_image"),
            NewsSavedArticle.has_source,
            func.coalesce(NewsSavedArticle.published_at, NewsSavedArticle.created_at).label(
                "order_at"
            ),
            literal(False, Boolean()).label("is_read"),
            literal(False, Boolean()).label("hidden"),
            literal(0).label("state_version"),
            literal(False, Boolean()).label("updated_since_read"),
            locale.c.title_text.label("title"),
            locale.c.preview_text.label("preview"),
            locale.c.figures_to_check,
            locale.c.search_text,
            locale.c.updated_at.label("locale_version"),
            _availability(locale).label("translation"),
            # A kept copy outlives the revision a label is filed under: it carries none.
            literal(None, ARRAY(String(NEWS_CATEGORY_MAX_CHARS))).label("categories"),
            literal(None, Boolean()).label("commercial"),
            literal(None, DateTime(timezone=True)).label("label_version"),
        )
        .outerjoin(locale, true())
        .where(NewsSavedArticle.user_id == owner, NewsSavedArticle.created_at <= as_of)
        .cte("news_cohort")
    )
