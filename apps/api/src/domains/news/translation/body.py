"""Explicit public article acquisition, before any translation admission or provider spend."""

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
    ExtractionLimits,
    ImageCandidate,
    extract_article_blocks,
)


async def acquire_body(source: NewsStoredContent) -> NewsStoredContent:
    """Retain a complete feed body, else extract a public page without holding a DB session.

    An unavailable page never becomes a supposedly full translated article. A
    feed-only excerpt remains readable under its explicit excerpt completeness.
    """
    if source.content_kind == NewsContentKind.FULL or source.url is None:
        return source
    try:
        return await _read_page(source)
    except TimeoutError:
        refuse(NewsError.CONTENT_UNAVAILABLE, 409)


async def _read_page(source: NewsStoredContent) -> NewsStoredContent:
    """One bounded extraction, with the same robots and pinned-hop policy as collection."""
    assert source.url is not None
    async with asyncio.timeout(settings.news_collection_timeout_seconds):
        async with PinnedAsyncClient(timeout=settings.news_http_timeout_seconds) as client:
            robots = news_robots()

            async def allowed(hop: str) -> bool:
                return await robots.allows(client, hop)

            fetched = await fetch_public(
                client,
                source.url,
                max_bytes=settings.news_http_max_bytes,
                user_agent=NEWS_USER_AGENT,
                may_fetch=allowed,
            )
        if fetched.outcome != FetchOutcome.OK:
            refuse(NewsError.CONTENT_UNAVAILABLE, 409)
        extracted = await asyncio.to_thread(
            extract_article_blocks,
            fetched.content,
            charset=fetched.charset,
            source_url=fetched.final_url,
            limits=ExtractionLimits(),
        )
    if not extracted.complete:
        refuse(NewsError.CONTENT_UNAVAILABLE, 409)
    return source.model_copy(
        update={
            "blocks": extracted.blocks,
            "images": _with_page_pictures(source.images, extracted.images),
            "content_kind": NewsContentKind.FULL,
        }
    )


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
