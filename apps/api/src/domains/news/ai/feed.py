"""Deterministic diverse preview selection; every displayed coverage number remains a SQL fact."""

from collections import defaultdict, deque
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    NEWS_AI_DAY_WINDOW_HOURS,
    NEWS_AI_FEED_CANDIDATES,
    NEWS_AI_SELECTION_MAX,
)
from src.domains.news.ai.schemas import (
    NewsAssistKind,
    NewsAssistSnapshot,
    NewsEvidence,
    NewsEvidenceArticle,
)
from src.domains.news.ai.subjects import read_subjects
from src.domains.news.article_service import read_news_article
from src.domains.news.models import NewsPreferences
from src.domains.news.queries import read_news_preview
from src.domains.news.read_schemas import NewsItem
from src.domains.news.snapshot import news_snapshot
from src.domains.news.translation.evidence import figure_marks
from src.domains.news.translation.schemas import NewsFigureMark, NewsReadContext
from src.infrastructure.web_content.html import NewsBlock


def select_diverse(items: tuple[NewsItem, ...]) -> tuple[NewsItem, ...]:
    """Round-robin by source within the explicitly bounded newest ready cohort."""
    sources: dict[UUID | None, deque[NewsItem]] = defaultdict(deque)
    for item in items:
        if item.title or item.preview:
            sources[item.subscription_id].append(item)
    selected: list[NewsItem] = []
    while any(sources.values()) and len(selected) < NEWS_AI_SELECTION_MAX:
        for queue in sources.values():
            if queue and len(selected) < NEWS_AI_SELECTION_MAX:
                selected.append(queue.popleft())
    return tuple(selected)


def _blocks(item: NewsItem) -> tuple[NewsBlock, ...]:
    """What a scheduled reading is given of an article: the words its lists show."""
    return (
        *((NewsBlock("news_title", "heading", item.title),) if item.title else ()),
        *((NewsBlock("news_preview", "paragraph", item.preview),) if item.preview else ()),
    )


async def _figure_marks(
    db: AsyncSession, context: NewsReadContext, item: NewsItem
) -> tuple[NewsFigureMark, ...]:
    """The publisher's own words for a figure in doubt: read only for an article holding one.

    Args:
        db: The caller's snapshot.
        context: The reader and their language.
        item: The article, as the list gives it.

    Returns:
        The marks of the words given to the reading.
    """
    if not item.figures_to_check:
        return ()
    view = await read_news_article(db, context, item.ref)
    return figure_marks(view.metadata, _blocks(item)) if view.metadata else ()


def _article(item: NewsItem, number: int, marks: tuple[NewsFigureMark, ...]) -> NewsEvidenceArticle:
    return NewsEvidenceArticle(
        id=number,
        ref=item.ref,
        title=item.title or "",
        source_label=item.source_label,
        subscription_id=item.subscription_id,
        published_at=item.published_at,
        scope="preview",
        blocks=_blocks(item),
        marks=marks,
        has_image=bool(item.has_image),
    )


async def prepare_feed_evidence(
    context: NewsReadContext, action: NewsAssistKind, *, now: datetime
) -> NewsAssistSnapshot | None:
    """No body fetch or translation; the optional feature uses only already prepared previews.

    Args:
        context: The reader and their language.
        action: The scheduled reading asked.
        now: The instant the day's window is counted back from.

    Returns:
        The day's evidence, or None when the window holds nothing readable.
    """
    async with news_snapshot() as db:
        preferences = await db.get(NewsPreferences, context.owner)
        if preferences is None:
            return None
        # The feed's readings are the DAY's (owner, 2026-12-01): what the sources published
        # over the declared window, so « the essentials » mean one thing to its reader.
        page = await read_news_preview(
            db,
            context.owner,
            language=context.language,
            limit=NEWS_AI_FEED_CANDIDATES,
            active_sources_only=True,
            now=now,
            since=now - timedelta(hours=NEWS_AI_DAY_WINDOW_HOURS),
        )
        selected = select_diverse(page.items)
        if not selected:
            return None
        documents = [
            _article(item, index, await _figure_marks(db, context, item))
            for index, item in enumerate(selected, start=1)
        ]
        evidence = NewsEvidence(
            language=context.language, total=page.total, documents=tuple(documents)
        )
        subjects, version = (
            await read_subjects(db, context.owner, evidence)
            if action == NewsAssistKind.CLASSIFY
            else ((), None)
        )
        if action == NewsAssistKind.CLASSIFY and not subjects:
            return None
        return NewsAssistSnapshot(
            action=action,
            evidence=evidence,
            subjects=subjects,
            topics_version=version,
            preferences_version=preferences.version,
        )
