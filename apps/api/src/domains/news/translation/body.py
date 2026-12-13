"""Explicit public article acquisition, before any translation admission or provider spend.

A feed never proves that its body is the whole article: a teaser, a beginning or a picture's
caption reads the same (ADR-402 amendment 2026-12-13). The publisher's page decides, read on
the person's explicit opening through the same robots and pinned-hop policy as collection.
"""

import asyncio

from src.core.config import settings
from src.core.constants import NEWS_IMAGE_CANDIDATES_MAX, NEWS_USER_AGENT
from src.domains.news.contracts import NewsContentKind
from src.domains.news.errors import NewsError, refuse
from src.domains.news.robots import news_robots
from src.domains.news.schemas import NewsStoredContent
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.web_content.fetch import FetchOutcome, fetch_public
from src.infrastructure.web_content.html import (
    ExtractedArticle,
    ExtractionLimits,
    ImageCandidate,
    NewsBlock,
    extract_article_blocks,
)


async def acquire_body(source: NewsStoredContent) -> NewsStoredContent:
    """The publisher's page decides what the article holds; the feed's own body is the fallback.

    A complete page is the article, its blocks carrying the structure a feed flattens, unless
    the feed's own body holds more than `news_feed_body_page_ratio` times its visible
    characters (a reading that lost the text). An unreadable page leaves the feed's own body readable as an excerpt; a feed that
    gave nothing beyond its lead is refused, and its lead stays shown. With no page to read,
    the record stays what it is.

    Args:
        source: The immutable revision or kept copy, as stored.

    Returns:
        The words to prepare, with the completeness the page established.

    Raises:
        BaseAPIException: ``NEWS_CONTENT_UNAVAILABLE`` (409), nothing readable beyond the lead.
    """
    if source.url is None:
        return source
    try:
        page = await _read_page(source.url)
    except TimeoutError:
        page = None
    if page is not None and page.complete:
        return _with_page(source, page)
    if _has_own_body(source):
        return source.model_copy(update={"content_kind": NewsContentKind.EXCERPT})
    refuse(NewsError.CONTENT_UNAVAILABLE, 409)


async def _read_page(url: str) -> ExtractedArticle | None:
    """One bounded extraction, with the same robots and pinned-hop policy as collection."""
    async with asyncio.timeout(settings.news_collection_timeout_seconds):
        async with PinnedAsyncClient(timeout=settings.news_http_timeout_seconds) as client:
            robots = news_robots()

            async def allowed(hop: str) -> bool:
                return await robots.allows(client, hop)

            fetched = await fetch_public(
                client,
                url,
                max_bytes=settings.news_http_max_bytes,
                user_agent=NEWS_USER_AGENT,
                may_fetch=allowed,
            )
        if fetched.outcome != FetchOutcome.OK:
            return None
        return await asyncio.to_thread(
            extract_article_blocks,
            fetched.content,
            charset=fetched.charset,
            source_url=fetched.final_url,
            limits=ExtractionLimits(),
        )


def _visible_length(blocks: tuple[NewsBlock, ...]) -> int:
    """Characters a reader sees, spaces aside: one measure for a flattened feed and a page."""
    return sum(len("".join(block.text.split())) for block in blocks)


def _with_page(source: NewsStoredContent, page: ExtractedArticle) -> NewsStoredContent:
    images = _with_page_pictures(source.images, page.images)
    if _visible_length(page.blocks) * settings.news_feed_body_page_ratio < _visible_length(
        source.blocks
    ):
        return source.model_copy(update={"images": images, "content_kind": NewsContentKind.FULL})
    return source.model_copy(
        update={"blocks": page.blocks, "images": images, "content_kind": NewsContentKind.FULL}
    )


def _has_own_body(source: NewsStoredContent) -> bool:
    """Whether the feed gave words beyond its lead: a lead alone is what the reader already shows."""
    words = "".join(" ".join(block.text for block in source.blocks).split())
    return bool(words) and words != "".join(source.summary.split())


def _with_page_pictures(
    declared: tuple[ImageCandidate, ...], page: tuple[ImageCandidate, ...]
) -> tuple[ImageCandidate, ...]:
    """The source's declared pictures first, then the page's, each once and within the bound.

    The page's pictures complete a feed that declared none; they never displace the one the
    publisher declared, which the article's card already shows.
    """
    merged: dict[str, ImageCandidate] = {}
    for image in (*declared, *page):
        merged.setdefault(image.url, image)
    return tuple(merged.values())[:NEWS_IMAGE_CANDIDATES_MAX]
