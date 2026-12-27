"""The articles a person saved, as a discussion reads them: what they chose to keep.

Never their feed: an article that merely arrived is no gesture of theirs, and every new one
would be a fact to interpret at every pass. Read through News' own doors — the saved page
(``read_news_page``: ownership, the person's language, words READY, an exact total, its own
continuation) and, for one known article, its localized view — on one short snapshot. No
source is read, nothing is prepared or translated, no model is asked.

News refuses in its own closed codes; a discussion reads two of them as facts of the fact
itself: an article no longer saved (or never this person's) is GONE, and a continuation
whose selection moved is STALE — never a failed source.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import NoReturn
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_PAGE_SIZE_MAX
from src.core.exceptions import BaseAPIException, ResourceConflictError, ResourceNotFoundError
from src.core.i18n import normalize_language
from src.core.read_budget import mark_read_opened
from src.core.tool_outcome import error_code_of
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.news.article_service import read_news_article
from src.domains.news.errors import NewsError
from src.domains.news.library import NewsSavedRepository
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsPage, NewsQuery
from src.domains.news.snapshot import news_snapshot
from src.domains.news.translation.evidence import listed_words
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsListedPart,
    NewsReadContext,
)
from src.domains.shared.discussion_lines import evidence_lines
from src.domains.shared.discussion_sources import (
    DiscussionEvidence,
    SourceKey,
    SourceReadRequest,
    SourceSnapshot,
    closed_source,
    semantic_version,
    source_snapshot,
)
from src.domains.users.active_reader import require_active_owner_read
from src.domains.users.models import User

_NOT_FOUND = 404


@dataclass(frozen=True, slots=True)
class _SavedArticle:
    """One saved article as a discussion reads it, whichever door read it."""

    id: UUID
    title: str
    preview: str | None
    source: str
    published_at: datetime | None
    saved_at: datetime
    figures_to_check: tuple[NewsListedPart, ...]


def saved_article_evidence(
    article: _SavedArticle, request: SourceReadRequest
) -> DiscussionEvidence:
    """Project a saved article into reported evidence: the publisher's words, kept by the person.

    A figure in doubt is said before the words holding it, never after: an excerpt cut
    between the two would give the figure alone.

    Args:
        article: The saved article.
        request: The read.

    Returns:
        The evidence; keeping an article is no proof of having read it.
    """
    lines = evidence_lines()
    frame = lines["saved_article_frame"].format(
        title=article.title,
        source=article.source,
        published=article.published_at.isoformat() if article.published_at else "unknown",
        saved_on=article.saved_at.date().isoformat(),
    )
    if article.preview:
        frame += "\n" + lines["saved_article_preview"].format(preview=article.preview)
    if article.figures_to_check:
        parts = " and ".join(article.figures_to_check)
        frame = lines["saved_article_to_check"].format(parts=parts) + "\n" + frame
    return DiscussionEvidence(
        reference=f"{SourceKey.NEWS.value}:{article.id}",
        source=SourceKey.NEWS,
        object_id=str(article.id),
        version=semantic_version((frame,)),
        observed_at=request.now,
        recorded_at=article.saved_at,
        assertion="reported",
        category="saved_article",
        excerpt=frame[: request.item_max_chars],
        excerpt_truncated=len(frame) > request.item_max_chars,
        usage_nuance=lines["saved_article_nuance"],
    )


def _detail_id(reference: str | None) -> UUID | None:
    if reference is None:
        return None
    source, value = reference.split(":", 1)
    if source != SourceKey.NEWS.value:
        raise ValueError("news reference source mismatch")
    return UUID(value)


async def _one(db: AsyncSession, owner: UUID, language: str, identity: UUID) -> _SavedArticle:
    """One saved article by its identity, as the page would tell it.

    Raises:
        BaseAPIException: News' own refusal (404) when the copy is not this person's.
        ResourceNotFoundError: Its words are not readable in the person's language.
    """
    saved = await NewsSavedRepository(db).owned(owner, identity)
    view = await read_news_article(
        db, NewsReadContext(owner, language), NewsContentRef(saved_id=identity)
    )
    # What the saved page would show of it, by the same rule: one article, one version.
    listed = listed_words(view.metadata) if view.metadata else None
    if listed is None or not listed.title:
        raise ResourceNotFoundError("news", f"{SourceKey.NEWS.value}:{identity}")
    return _SavedArticle(
        id=identity,
        title=listed.title,
        preview=listed.preview or None,
        source=view.source_label,
        published_at=view.published_at,
        saved_at=saved.created_at,
        figures_to_check=listed.figures_to_check,
    )


async def _read_saved(
    db: AsyncSession, request: SourceReadRequest, identity: UUID | None
) -> NewsPage | _SavedArticle | BaseAPIException:
    """Read the saved page, or one saved article, on the caller's snapshot.

    A refusal is RETURNED, never raised through the snapshot: whatever crosses the session's
    door rolls it back and is counted (``db_transaction_rollback_total``), and a saved article
    that left is an ordinary fact of a discussion's re-read, not a failed transaction.

    Args:
        db: The caller's ``news_snapshot`` session.
        request: The bounded read.
        identity: The saved article a detail read names; None for the page.

    Returns:
        The page, the article, or the refusal News answered.
    """
    owner = request.owner_id
    try:
        await require_active_owner_read(db, owner)
        await require_capability_fresh(db, PlatformCapability.NEWS)
        language = normalize_language(
            await db.scalar(select(User.language).where(User.id == owner))
        )
        mark_read_opened(owner)
        if identity is not None:
            return await _one(db, owner, language, identity)
        return await read_news_page(
            db,
            owner,
            NewsQuery(
                surface="saved",
                translation="ready",
                search=request.request.query,
                limit=min(request.item_limit, NEWS_PAGE_SIZE_MAX),
                cursor=request.cursor,
            ),
            language=language,
            now=request.now,
        )
    except BaseAPIException as refusal:
        return refusal


def _raise_as_fact(refusal: BaseAPIException, reference: str | None) -> NoReturn:
    """Raise News' refusal as a discussion reads it: by what it declares, never by its words.

    A 404 has one meaning. A 409 has several in News (a job busy, a conflict, a switch
    off): only the code News declares for a moved selection reads as a stale continuation.

    Args:
        refusal: What News answered.
        reference: The reference a detail read named.

    Raises:
        ResourceNotFoundError: A 404 — the article is no longer saved, or was never theirs.
        ResourceConflictError: The continuation's selection moved (``NEWS_STALE_CURSOR``).
        BaseAPIException: Any other refusal, as it is (an inactive account, News switched
            off, a conflict of another kind): the gateway says a source it could not read.
    """
    if refusal.status_code == _NOT_FOUND:
        raise ResourceNotFoundError("news", reference) from refusal
    if error_code_of(refusal.detail) == NewsError.STALE_CURSOR:
        raise ResourceConflictError(
            "discussion_source", detail={"error_code": "STALE_CURSOR"}
        ) from refusal
    raise refusal


def _page_snapshot(page: NewsPage, request: SourceReadRequest) -> SourceSnapshot:
    """The saved page as the read's snapshot: the exact total and News' own continuation."""
    items = tuple(
        saved_article_evidence(
            _SavedArticle(
                id=item.id,
                title=item.title,
                preview=item.preview,
                source=item.source_label,
                published_at=item.published_at,
                saved_at=item.first_seen_at,
                figures_to_check=item.figures_to_check,
            ),
            request,
        )
        for item in page.items
        if item.title
    )
    more = page.next_cursor is not None
    return source_snapshot(
        request,
        status="truncated" if more else "ok" if items else "empty",
        items=items,
        total=page.total,
        coverage_kind="active_facts",
        complete=not (more or request.cursor or request.request.query),
        cursor=page.next_cursor,
    )


class SavedArticleDiscussionSource:
    """The articles the person saved in their News."""

    async def read(self, request: SourceReadRequest) -> SourceSnapshot:
        """Read one page of saved articles, or one by reference.

        Args:
            request: The bounded read.

        Returns:
            The page with the selection's exact total; closed when the person did not consent
            to the source.

        Raises:
            ValueError: The request or its reference is for another source.
            AuthorizationError: The account is inactive, or the instance switched News off
                (the gateway reads it as a closed source).
            ResourceNotFoundError: A detail read names nothing the person saved.
            ResourceConflictError: The continuation's selection moved (``STALE_CURSOR``).
        """
        if request.request.source != SourceKey.NEWS:
            raise ValueError("news source mismatch")
        if SourceKey.NEWS not in request.allowed_sources:
            return closed_source(request, disabled=True, reason="consent")
        identity = _detail_id(request.request.reference)
        async with news_snapshot() as db:
            read = await _read_saved(db, request, identity)
        if isinstance(read, BaseAPIException):
            _raise_as_fact(read, request.request.reference)
        if isinstance(read, _SavedArticle):
            return source_snapshot(
                request,
                status="ok",
                items=(saved_article_evidence(read, request),),
                total=1,
                coverage_kind="active_facts",
            )
        return _page_snapshot(read, request)


__all__ = ["SavedArticleDiscussionSource", "saved_article_evidence"]
