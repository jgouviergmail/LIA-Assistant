"""The feed's News (ADR-422): the articles of the person's sources that appeared in the window.

Read through News' own window (``news/window.read_window`` on ``news_snapshot``: the person's
subscriptions, their curation, their favourite categories when they chose some, one filtered
statement for the rows and the exact total), in the person's language, its words READY — an
article still awaiting its translation joins the feed once it can be read. The window places an
undated article by its first observation. Offered while the instance offers News and the person
follows a source; a card opens the article in News, named as News' reader names it (the article
at its revision): the article alone opened its « no longer available » page (2026-12-16).
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import JsonValue

from src.core.constants import NEWS_PAGE_SIZE_MAX
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedIllustration, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import clipped
from src.domains.news.read_schemas import NewsItem
from src.domains.news.snapshot import news_snapshot
from src.domains.news.translation.schemas import NewsContentRef
from src.domains.news.window import follows_a_source, read_window
from src.infrastructure.database.session import get_db_context


def _reference(ref: NewsContentRef) -> dict[str, str]:
    """The article as News' reader names it: at its revision, or the person's saved copy."""
    return {key: str(value) for key, value in ref.model_dump().items() if value is not None}


def news_card(item: NewsItem) -> FeedCardDraft:
    """An article's card: its translated title and preview, its source, its picture."""
    return FeedCardDraft(
        kind=FeedKind.NEWS,
        item_key=str(item.id),
        occurred_at=item.published_at or item.first_seen_at,
        title=clipped(item.title, FEED_TITLE_MAX_CHARS) or "",
        excerpt=clipped(item.preview, FEED_EXCERPT_MAX_CHARS),
        facts=(
            FeedFact(
                label_key="news",
                values={
                    "source": item.source_label,
                    "category": item.categories[0].value if item.categories else None,
                    # Said as a badge beside the kind: the title and the excerpt are shown here.
                    **({"figures_to_check": True} if item.figures_to_check else {}),
                },
            ),
        ),
        illustration=FeedIllustration(
            type="news",
            data={"ref": item.ref.model_dump(mode="json"), "available": item.has_image},
        ),
        target=FeedTarget(type="news_article", params=_reference(item.ref)),
    )


class NewsSource(LocalSource):
    """The articles of the person's sources, published (or first seen) during the window."""

    kind: ClassVar[FeedKind] = FeedKind.NEWS

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers News and the person follows a source."""
        if not await is_capability_enabled(PlatformCapability.NEWS):
            return False
        async with get_db_context() as db:
            return await follows_a_source(db, ctx.user.id)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's readable articles, the newest first, with their exact total."""
        async with news_snapshot() as db:
            page = await read_window(
                db,
                ctx.user.id,
                language=ctx.language,
                now=ctx.now,
                since=ctx.since,
                limit=min(ctx.cap, NEWS_PAGE_SIZE_MAX),
            )
        return capped(self.kind, [news_card(item) for item in page.items], page.total, ctx.cap)
