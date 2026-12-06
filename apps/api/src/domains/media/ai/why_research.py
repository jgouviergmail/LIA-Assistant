"""What « Why watch it » reads on the public web before it writes (owner request 2026-12-05).

« Not a paraphrase of the synopsis »: the brief compiles what critics, viewers and reference
works say of a work. Three searches, one per angle (``core/i18n_media_research``) — its
reception, the anecdotes of its making, its director's career — run one after the other through
the shared door (``connectors/public_search``): the person's own Brave key, else the instance's
search, else none. A result is kept only when it belongs to a declared specialised site
(``why_sites``); the kept pages are READ through the public fetcher (robots.txt honoured, under
LIA's Media identity), a few at a time, each within its own wait, and one that cannot be read
keeps what the search showed of it. Their words are untrusted, like any page's.

Never raises. Research no search of which answered is « unavailable », one that kept nothing
« empty », and a person with no search offered « disabled » (ADR-292): the brief is then
written from the catalogue's facts and says so. No database session spans the network
(ADR-304); what was read is filed by the click, under its run (``door.MediaAIClick.note``).
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import (
    MEDIA_AI_WHY_EXCERPT_CHARS,
    MEDIA_AI_WHY_PAGE_CHARS,
    MEDIA_AI_WHY_PAGE_CONCURRENCY,
    MEDIA_AI_WHY_PAGE_SECONDS,
    MEDIA_AI_WHY_PAGES_MAX,
    MEDIA_AI_WHY_PAGES_PER_ANGLE,
    MEDIA_AI_WHY_PAGES_READ_MAX,
    MEDIA_AI_WHY_RESEARCH_SECONDS,
    MEDIA_AI_WHY_RESULTS_ASKED,
    MEDIA_AI_WHY_TITLE_CHARS,
    MEDIA_USER_AGENT,
)
from src.core.i18n_media_research import (
    MEDIA_RESEARCH_ANGLES,
    MediaResearchAngle,
    media_research_words,
)
from src.core.text_clip import clip_on_word
from src.domains.connectors.clients.normalizers.html_text import html_to_text
from src.domains.connectors.instance_search import WebLink
from src.domains.connectors.public_search import (
    PublicSearchProvider,
    bounded_query,
    offered_public_search,
    search_public_web,
)
from src.domains.media.ai.why_sites import WhySite, site_of
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.web_content.fetch import FetchOutcome, fetch_public
from src.infrastructure.web_content.html import (
    ExtractionLimits,
    NewsBlock,
    extract_article_blocks,
)
from src.infrastructure.web_content.robots import RobotsCache, loop_robots

logger = structlog.get_logger(__name__)

#: What became of the research, as the brief says it (ADR-292's vocabulary).
type WhyResearchStatus = Literal["used", "empty", "unavailable", "disabled"]
#: The block kinds whose words a page hands the model (a heading or a caption is not read).
_READ_KINDS = frozenset({"paragraph", "list_item", "quote"})


@dataclass(frozen=True, slots=True)
class WhySubject:
    """What the searches are about.

    Attributes:
        title: The work's title, in the reader's language when the catalogue holds one.
        year: Its release (or first airing) year, when known.
        people: Its directors (a series' creators), in its credits' order.
    """

    title: str
    year: int | None
    people: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WhyPage:
    """One page of a specialised site, as the model reads it.

    Attributes:
        number: Its local number, what the brief cites it by.
        angle: What its search was made for.
        site: The declared site it belongs to.
        url: Its address.
        title: Its title, plain and bounded.
        text: Its words read, else what the search showed of it, plain and bounded.
        read: ``page`` when the page itself was read, ``excerpt`` otherwise.
    """

    number: int
    angle: MediaResearchAngle
    site: WhySite
    url: str
    title: str
    text: str
    read: Literal["page", "excerpt"]


@dataclass(frozen=True, slots=True)
class WhyResearch:
    """What the research became, and what its consultation rows need.

    Attributes:
        status: Used, empty, unavailable or disabled.
        provider: The search that served, when one was offered.
        pages: The pages kept, numbered.
        searched: How many searches were made.
        failed: No search answered: « could not look », never « found nothing ».
        pages_asked: How many pages the fetcher was asked for.
        pages_opened: How many of them could be read.
        duration_ms: How long the research took.
    """

    status: WhyResearchStatus
    provider: PublicSearchProvider | None = None
    pages: tuple[WhyPage, ...] = ()
    searched: int = 0
    failed: bool = False
    pages_asked: int = 0
    pages_opened: int = 0
    duration_ms: int = 0


@dataclass(frozen=True, slots=True)
class _Found:
    """A search result on a declared site, before it is read."""

    angle: MediaResearchAngle
    site: WhySite
    url: str
    title: str
    excerpt: str


def queries_for(subject: WhySubject, language: str) -> list[tuple[MediaResearchAngle, str]]:
    """The searches of a work, in the order they run.

    Args:
        subject: What they are about.
        language: The reader's language: the angle's words are in it.

    Returns:
        One search per angle that has words to search: the director's career needs a name.
    """
    work = f"{subject.title} {subject.year}" if subject.year else subject.title
    queries: list[tuple[MediaResearchAngle, str]] = []
    for angle in MEDIA_RESEARCH_ANGLES:
        head = subject.people[0] if angle == "director" and subject.people else work
        if angle == "director" and not subject.people:
            continue
        query = bounded_query(head, media_research_words(angle, language))
        if query is not None:
            queries.append((angle, query))
    return queries


def _plain(text: str, limit: int) -> str:
    """Words a provider or a page holds, as plain bounded text."""
    return clip_on_word(" ".join(html_to_text(text).split()), limit)


def kept_results(found: Sequence[tuple[MediaResearchAngle, Sequence[WebLink]]]) -> list[_Found]:
    """The results on a declared site, angle after angle, an address once.

    Args:
        found: What each search returned, best first, in the order the searches ran.

    Returns:
        At most ``MEDIA_AI_WHY_PAGES_PER_ANGLE`` per angle and ``MEDIA_AI_WHY_PAGES_MAX`` in all.
    """
    kept: list[_Found] = []
    seen: set[str] = set()
    for angle, links in found:
        taken = 0
        for link in links:
            if taken >= MEDIA_AI_WHY_PAGES_PER_ANGLE or len(kept) >= MEDIA_AI_WHY_PAGES_MAX:
                break
            try:
                scheme = urlsplit(link.url).scheme
            except ValueError:
                continue
            site = site_of(link.url)
            title = _plain(link.title, MEDIA_AI_WHY_TITLE_CHARS)
            if scheme not in ("http", "https") or site is None or not title or link.url in seen:
                continue
            seen.add(link.url)
            kept.append(
                _Found(
                    angle, site, link.url, title, _plain(link.excerpt, MEDIA_AI_WHY_EXCERPT_CHARS)
                )
            )
            taken += 1
    return kept


@dataclass(slots=True)
class _Searches:
    """What the searches answered so far: kept if the research's wait ends meanwhile."""

    found: list[tuple[MediaResearchAngle, list[WebLink]]]
    made: int = 0


async def _search(
    queries: Sequence[tuple[MediaResearchAngle, str]],
    searches: _Searches,
    *,
    owner: UUID,
    language: str,
    provider: PublicSearchProvider,
    key: str | None,
) -> None:
    """Run the searches one after the other into ``searches``; an angle that fails is left out.

    One after the other, never together: a person's own key may allow a search a second. What
    answered stays in ``searches`` if the research's wait ends meanwhile.
    """
    for angle, query in queries:
        searches.made += 1
        try:
            links = await search_public_web(
                owner, language, query, provider, key, count=MEDIA_AI_WHY_RESULTS_ASKED
            )
        except Exception as error:
            # One angle's failure is a stated fact of the research, never a refusal of the act.
            # The type, never the message: an error text can quote the query (ADR-317).
            logger.warning(
                "media_why_search_failed",
                provider=provider,
                angle=angle,
                error_type=type(error).__name__,
            )
            continue
        searches.found.append((angle, links))


def page_text(blocks: Sequence[NewsBlock]) -> str:
    """A page's readable words, in its order, bounded: what a critic or a reference writes.

    Args:
        blocks: The page's extracted blocks.

    Returns:
        The words of its paragraphs, lists and quotations, joined and cut on a word.
    """
    parts: list[str] = []
    size = 0
    for block in blocks:
        text = " ".join(block.text.split())
        if block.kind not in _READ_KINDS or not text:
            continue
        parts.append(text)
        size += len(text) + 1
        if size >= MEDIA_AI_WHY_PAGE_CHARS:
            break
    return clip_on_word(" ".join(parts), MEDIA_AI_WHY_PAGE_CHARS)


async def _read(url: str, client: PinnedAsyncClient, robots: RobotsCache) -> str | None:
    """A page's words; None when it cannot be read as an article."""

    async def allowed(hop: str) -> bool:
        return await robots.allows(client, hop)

    try:
        async with asyncio.timeout(MEDIA_AI_WHY_PAGE_SECONDS):
            fetched = await fetch_public(
                client,
                url,
                max_bytes=settings.news_http_max_bytes,
                user_agent=MEDIA_USER_AGENT,
                may_fetch=allowed,
            )
            if fetched.outcome != FetchOutcome.OK:
                return None
            extracted = await asyncio.to_thread(
                extract_article_blocks,
                fetched.content,
                charset=fetched.charset,
                source_url=fetched.final_url,
                limits=ExtractionLimits(),
            )
    except Exception as error:
        logger.info("media_why_page_unread", error_type=type(error).__name__)
        return None
    return page_text(extracted.blocks) or None


@dataclass(slots=True)
class _Reads:
    """What the fetcher read so far: kept if the research's wait ends meanwhile."""

    words: dict[int, str]
    asked: int = 0
    opened: int = 0


async def _read_pages(found: Sequence[_Found], reads: _Reads) -> None:
    """Read the kept pages into ``reads``, a few at a time, in ``found``'s order of priority."""
    order = list(range(min(len(found), MEDIA_AI_WHY_PAGES_READ_MAX)))
    gate = asyncio.Semaphore(MEDIA_AI_WHY_PAGE_CONCURRENCY)
    async with PinnedAsyncClient(timeout=settings.news_http_timeout_seconds) as client:
        robots = loop_robots(MEDIA_USER_AGENT)

        async def one(index: int) -> None:
            async with gate:
                reads.asked += 1
                text = await _read(found[index].url, client, robots)
            if text is not None:
                reads.opened += 1
                reads.words[index] = text

        await asyncio.gather(*(one(index) for index in order))


def numbered_pages(found: Sequence[_Found], words: dict[int, str]) -> tuple[WhyPage, ...]:
    """The kept results as the model reads them: numbered, read or as the search showed them.

    Args:
        found: The kept results, in their order.
        words: What the fetcher read of them, by position.

    Returns:
        The pages that hold words, numbered from 1.
    """
    pages: list[WhyPage] = []
    for index, result in enumerate(found):
        read = words.get(index)
        text = read or result.excerpt
        if not text:
            continue
        pages.append(
            WhyPage(
                number=len(pages) + 1,
                angle=result.angle,
                site=result.site,
                url=result.url,
                title=result.title,
                text=text,
                read="page" if read else "excerpt",
            )
        )
    return tuple(pages)


async def research_work(subject: WhySubject, *, owner: UUID, language: str) -> WhyResearch:
    """Research a work on the specialised sites, once. Never raises.

    Args:
        subject: What the searches are about.
        owner: Whose click it is: their search, their key.
        language: The reader's language.

    Returns:
        The research: used with its pages, empty, unavailable, or disabled.
    """
    try:
        provider, key = await offered_public_search(owner)
    except Exception as error:
        # The offer is read in a session of its own: a failure there is « could not look ».
        logger.warning("media_why_search_offer_unread", error_type=type(error).__name__)
        return WhyResearch(status="unavailable", failed=True)
    if provider is None:
        return WhyResearch(status="disabled")
    queries = queries_for(subject, language)
    if not queries:
        return WhyResearch(status="empty", provider=provider)
    started = perf_counter()
    searches = _Searches(found=[])
    kept: list[_Found] = []
    reads = _Reads(words={})
    try:
        async with asyncio.timeout(MEDIA_AI_WHY_RESEARCH_SECONDS):
            await _search(
                queries, searches, owner=owner, language=language, provider=provider, key=key
            )
            kept = kept_results(searches.found)
            await _read_pages(kept, reads)
    except TimeoutError:
        # What answered before the wait ended stays: a page unread keeps its excerpt.
        logger.warning(
            "media_why_research_timed_out", answered=len(searches.found), asked=len(queries)
        )
    duration_ms = int((perf_counter() - started) * 1000)
    if not searches.found:
        return WhyResearch(
            status="unavailable",
            provider=provider,
            searched=searches.made,
            failed=True,
            duration_ms=duration_ms,
        )
    if not kept:
        kept = kept_results(searches.found)
    pages = numbered_pages(kept, reads.words)
    return WhyResearch(
        status="used" if pages else "empty",
        provider=provider,
        pages=pages,
        searched=searches.made,
        pages_asked=reads.asked,
        pages_opened=reads.opened,
        duration_ms=duration_ms,
    )


__all__ = [
    "WhyPage",
    "WhyResearch",
    "WhyResearchStatus",
    "WhySubject",
    "kept_results",
    "numbered_pages",
    "page_text",
    "queries_for",
    "research_work",
]
