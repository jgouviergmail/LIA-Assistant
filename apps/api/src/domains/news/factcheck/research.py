"""The research of a fact-check: searches restricted to the chosen sources, best pages read.

Step 4 of the owner's method, with no model: for each claim, each reference source it chose
is searched for the claim's own words, restricted to that source's site, through the search
that serves the person (their own key, else the instance's: ADR-382). The best page of each
source is then READ through the public fetcher (pinned address, robots, bounded size:
ADR-326), because an exact value and its date are rarely in what a search engine shows; the
passages that bear on the claim are kept. A page that cannot be read leaves what the search
showed of it, and says so (`read: excerpt`).

Every bound is stated, never silent: a source that could not be searched, returned nothing, was
left out by the search budget or by the research's deadline is a named gap, the blind spots a
reader is shown; what the deadline did not reach keeps what came before it. No
database session spans a network wait (ADR-304) and the search is filed in the consultation
register under the act's run (ADR-263).
"""

import asyncio
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from urllib.parse import urlsplit
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import (
    NEWS_AI_WEB_EXCERPT_MAX_CHARS,
    NEWS_AI_WEB_TITLE_MAX_CHARS,
    NEWS_FACT_PAGE_CONCURRENCY,
    NEWS_FACT_PAGE_SECONDS,
    NEWS_FACT_PAGES_MAX,
    NEWS_FACT_PASSAGE_MAX_CHARS,
    NEWS_FACT_PASSAGES_PER_PAGE,
    NEWS_FACT_RESEARCH_SECONDS,
    NEWS_FACT_RESULTS_PER_SEARCH,
    NEWS_FACT_SEARCHES_MAX,
    NEWS_USER_AGENT,
)
from src.domains.connectors.clients.normalizers.html_text import html_to_text
from src.domains.connectors.instance_search import WebLink
from src.domains.news.ai import web_context
from src.domains.news.consultations import NEWS_MANUAL_SURFACE, NEWS_PAGE_SECTION
from src.domains.news.contracts import NewsSearchProvider
from src.domains.news.factcheck.registry import FACT_SOURCES, FactSource, SourceNature
from src.domains.news.factcheck.schemas import (
    FactGapReason,
    NewsFactClaim,
    NewsFactDocument,
    NewsFactGap,
    NewsFactResearch,
)
from src.domains.news.robots import news_robots
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.web_content.fetch import FetchOutcome, fetch_public
from src.infrastructure.web_content.html import ExtractionLimits, NewsBlock, extract_article_blocks
from src.infrastructure.web_content.robots import RobotsCache

logger = structlog.get_logger(__name__)

FACT_TITLE_BLOCK = "title"
FACT_EXCERPT_BLOCK = "excerpt"
_WORD = re.compile(r"[^\W\d_]{4,}", re.UNICODE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
#: A figure of the claim found in a passage weighs more than a word: it is what is checked.
_NUMBER_WEIGHT = 3


@dataclass(frozen=True, slots=True)
class NewsFactReading:
    """What the research became, and what its consultation rows need.

    Attributes:
        research: The reading as it travels with the act.
        failed: Whether the search service could not be read at all.
        duration_ms: How long the research took; zero when none was made.
        pages_asked: Pages whose reading through the public fetcher began.
        pages_opened: Pages among them that could be read as an article.
    """

    research: NewsFactResearch
    failed: bool = False
    duration_ms: int = 0
    pages_asked: int = 0
    pages_opened: int = 0


@dataclass(slots=True)
class PageReads:
    """What reading the closest pages gave, filled as each page is read.

    Filled in place, so a deadline that ends the reading keeps what came before it.

    Attributes:
        passages: Each read page's passages for its claim, by its position among the pages
            found; a page left out, unread or holding no passage is absent.
        asked: Pages whose reading began.
        opened: Pages that could be read as an article, a passage found or not.
    """

    passages: dict[int, tuple[NewsBlock, ...]] = field(default_factory=dict)
    asked: int = 0
    opened: int = 0


@dataclass(frozen=True, slots=True)
class _Lookup:
    """One search to make: a claim, one of its sources, the words to search."""

    claim: NewsFactClaim
    source: FactSource
    query: str


@dataclass(frozen=True, slots=True)
class _Found:
    """A page a source returned for a claim, with how much of the claim its words hold.

    Attributes:
        lookup: The search that found it.
        url: Its address, as the search returned it.
        title: Its title, as plain bounded words.
        excerpt: What the search showed of it.
        score: How many of the claim's words and figures the title and the excerpt hold.
        leading: Whether it is the closest page of its search: the one worth reading.
    """

    lookup: _Lookup
    url: str
    title: str
    excerpt: str
    score: int
    leading: bool


def _lookups(claims: Sequence[NewsFactClaim]) -> tuple[list[_Lookup], list[NewsFactGap]]:
    """Every search the claims ask for, the first source of each claim first, within the budget.

    Returns:
        The searches to make, then the gaps of those the budget leaves out.
    """
    wanted: list[_Lookup] = []
    for rank in range(max((len(claim.sources) for claim in claims), default=0)):
        for claim in claims:
            if rank < len(claim.sources):
                query = claim.queries[rank % len(claim.queries)]
                wanted.append(_Lookup(claim, FACT_SOURCES[claim.sources[rank]], query))
    left_out = [
        NewsFactGap(claim=lookup.claim.id, source=lookup.source.key, reason="not_searched")
        for lookup in wanted[NEWS_FACT_SEARCHES_MAX:]
    ]
    return wanted[:NEWS_FACT_SEARCHES_MAX], left_out


def _shown(lookup: _Lookup, link: WebLink) -> tuple[str, str] | None:
    """A link's title and excerpt as plain bounded words; None when it is no page of the source."""
    try:
        address = urlsplit(link.url)
    except ValueError:
        return None
    if address.scheme not in ("http", "https") or address.username or address.password:
        return None
    if not lookup.source.holds(link.url):
        return None
    title = html_to_text(link.title).strip()[:NEWS_AI_WEB_TITLE_MAX_CHARS].strip()
    if not title:
        return None
    return title, html_to_text(link.excerpt).strip()[:NEWS_AI_WEB_EXCERPT_MAX_CHARS].strip()


def _matches(lookup: _Lookup, links: Sequence[WebLink]) -> list[_Found]:
    """The source's pages that bear on the claim, the closest first.

    A search engine's first link is often beside the question. A page is kept when its title
    and excerpt hold words or figures of the claim, ranked by how many; one that holds none is
    not about the claim and is left out, so that « no result » is said rather than a page read
    for nothing. Measured on a first real check (2026-12-02): the first link of each search
    held two to four of a claim's eighteen words and none of its figures.

    Args:
        lookup: The search made.
        links: What it returned, best first for the engine.

    Returns:
        At most ``NEWS_FACT_RESULTS_PER_SEARCH`` pages; the first is the one worth reading.
    """
    words, numbers = _signals(lookup.claim)
    scored: list[tuple[int, int, str, str, str]] = []
    seen: set[str] = set()
    for position, link in enumerate(links):
        shown = None if link.url in seen else _shown(lookup, link)
        if shown is None:
            continue
        seen.add(link.url)
        score = _score(words, numbers, " ".join(shown))
        if score > 0:
            scored.append((score, position, link.url, *shown))
    closest = sorted(scored, key=lambda item: (-item[0], item[1]))[:NEWS_FACT_RESULTS_PER_SEARCH]
    return [
        _Found(lookup, url, title, excerpt, score, rank == 0)
        for rank, (score, _, url, title, excerpt) in enumerate(closest)
    ]


@dataclass(slots=True)
class _Searched:
    """What the searches gave so far, written as each ends: a deadline keeps all of it.

    Attributes:
        found: The pages the searches returned, in search order.
        gaps: The searches that gave nothing, and why.
        made: How many searches were asked of the provider, one cut by the deadline included.
        answered: How many of them answered, with pages or with none.
        settled: How many lookups, from the first, have their outcome: pages or a gap.
    """

    found: list[_Found] = field(default_factory=list)
    gaps: list[NewsFactGap] = field(default_factory=list)
    made: int = 0
    answered: int = 0
    settled: int = 0

    def gap(self, lookup: _Lookup, reason: FactGapReason) -> None:
        """Name one search that gave nothing, and why."""
        self.gaps.append(
            NewsFactGap(claim=lookup.claim.id, source=lookup.source.key, reason=reason)
        )


async def _search(
    lookups: Sequence[_Lookup],
    searched: _Searched,
    *,
    owner: UUID,
    language: str,
    provider: NewsSearchProvider,
    key: str | None,
) -> None:
    """Run the searches one after the other, each written to ``searched`` as it ends.

    A person's own key may allow one search a second.
    """
    for lookup in lookups:
        await _search_one(
            lookup, searched, owner=owner, language=language, provider=provider, key=key
        )
        searched.settled += 1


async def _search_one(
    lookup: _Lookup,
    searched: _Searched,
    *,
    owner: UUID,
    language: str,
    provider: NewsSearchProvider,
    key: str | None,
) -> None:
    """One search of one source for one claim: its pages, or the gap it leaves."""
    query = web_context.search_query(lookup.query, f"site:{lookup.source.site}")
    if query is None:
        searched.gap(lookup, "no_result")
        return
    searched.made += 1
    try:
        links = await web_context.search_links(owner, language, query, provider, key)
    except Exception as error:
        # The type, never the message: an error text can quote the query (ADR-317).
        searched.gap(lookup, "search_failed")
        logger.warning(
            "news_fact_search_failed",
            provider=provider,
            source=lookup.source.key,
            error_type=type(error).__name__,
        )
        return
    searched.answered += 1
    matches = _matches(lookup, links)
    if matches:
        searched.found.extend(matches)
    else:
        searched.gap(lookup, "no_result")


def _signals(claim: NewsFactClaim) -> tuple[set[str], set[str]]:
    """What a passage is recognised by: the claim's words, and its figures."""
    text = " ".join((claim.statement, *claim.queries))
    return {word.casefold() for word in _WORD.findall(text)}, set(_NUMBER.findall(text))


def _score(words: set[str], numbers: set[str], text: str) -> int:
    """How much of a claim a text holds: its distinct words, its figures weighing more."""
    held = {word.casefold() for word in _WORD.findall(text)}
    return len(words & held) + _NUMBER_WEIGHT * len(numbers & set(_NUMBER.findall(text)))


def passages_for(claim: NewsFactClaim, blocks: Sequence[NewsBlock]) -> tuple[NewsBlock, ...]:
    """The blocks of a page that bear on a claim, in the page's order.

    A block is scored by the claim's distinct words and figures it holds, a figure weighing
    more than a word. The best ones are kept; a block that holds none of them never is.

    Args:
        claim: The claim the page was found for.
        blocks: The page's readable blocks.

    Returns:
        At most ``NEWS_FACT_PASSAGES_PER_PAGE`` passages, each within
        ``NEWS_FACT_PASSAGE_MAX_CHARS``; empty when the page says nothing of the claim.
    """
    words, numbers = _signals(claim)
    scored: list[tuple[int, int, NewsBlock]] = []
    for position, block in enumerate(blocks):
        score = _score(words, numbers, block.text)
        if score > 0:
            scored.append((score, position, block))
    best = sorted(scored, key=lambda item: (-item[0], item[1]))[:NEWS_FACT_PASSAGES_PER_PAGE]
    return tuple(
        NewsBlock(block.id, block.kind, block.text[:NEWS_FACT_PASSAGE_MAX_CHARS])
        for _, _, block in sorted(best, key=lambda item: item[1])
    )


async def _read(
    found: _Found, client: PinnedAsyncClient, robots: RobotsCache
) -> tuple[NewsBlock, ...] | None:
    """A page's passages for its claim; None when it cannot be read as an article."""

    async def allowed(hop: str) -> bool:
        return await robots.allows(client, hop)

    try:
        async with asyncio.timeout(NEWS_FACT_PAGE_SECONDS):
            fetched = await fetch_public(
                client,
                found.url,
                max_bytes=settings.news_http_max_bytes,
                user_agent=NEWS_USER_AGENT,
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
        logger.info(
            "news_fact_page_unread", source=found.lookup.source.key, error_type=type(error).__name__
        )
        return None
    return passages_for(found.lookup.claim, extracted.blocks) if extracted.complete else None


def _document(found: _Found, number: int, passages: Sequence[NewsBlock]) -> NewsFactDocument | None:
    """A found page as the act reads it: its passages, else what the search showed of it."""
    title = NewsBlock(FACT_TITLE_BLOCK, "heading", found.title)
    if passages:
        blocks: tuple[NewsBlock, ...] = (title, *passages)
        read = "page"
    elif found.excerpt:
        blocks = (title, NewsBlock(FACT_EXCERPT_BLOCK, "paragraph", found.excerpt))
        read = "excerpt"
    else:
        return None
    return NewsFactDocument(
        id=number,
        claim=found.lookup.claim.id,
        source=found.lookup.source.key,
        url=found.url,
        title=found.title,
        read=read,
        blocks=blocks,
    )


async def _read_pages(found: Sequence[_Found], reads: PageReads) -> None:
    """Read the best pages, the primary sources first, a few at a time.

    Args:
        found: The pages the searches returned.
        reads: Filled as each page is read: its passages, by its position in ``found``, and
            how many pages were asked and could be read. A page the budget or the deadline
            leaves out is never asked; one that cannot be read is asked and not opened.
    """
    # Only the closest page of each search is read: the others stay what the search showed.
    order = sorted(
        (index for index, page in enumerate(found) if page.leading),
        key=lambda index: (
            found[index].lookup.source.nature != SourceNature.PRIMARY,
            -found[index].score,
            index,
        ),
    )[:NEWS_FACT_PAGES_MAX]
    gate = asyncio.Semaphore(NEWS_FACT_PAGE_CONCURRENCY)
    async with PinnedAsyncClient(timeout=settings.news_http_timeout_seconds) as client:
        robots = news_robots()

        async def one(index: int) -> None:
            async with gate:
                reads.asked += 1
                passages = await _read(found[index], client, robots)
            if passages is None:
                return
            reads.opened += 1
            if passages:
                reads.passages[index] = passages

        await asyncio.gather(*(one(index) for index in order))


async def research_claims(
    claims: Sequence[NewsFactClaim], *, owner: UUID, language: str, first_number: int
) -> NewsFactReading:
    """Research the claims in their reference sources, once. Never raises.

    Args:
        claims: The admitted claims, each with its chosen sources and its searches.
        owner: Whose act this is.
        language: The reader's language.
        first_number: The local number of the first document (one past the article's).

    Returns:
        The reading: used with its documents, empty, unavailable, or disabled.
    """
    provider, key = await web_context.offered_search(owner)
    if provider is None:
        return NewsFactReading(NewsFactResearch(status="disabled"))
    lookups, gaps = _lookups(claims)
    started = perf_counter()
    searched = _Searched()
    reads = PageReads()
    unreached: FactGapReason = "timed_out"
    try:
        async with asyncio.timeout(NEWS_FACT_RESEARCH_SECONDS):
            await _search(
                lookups, searched, owner=owner, language=language, provider=provider, key=key
            )
            await _read_pages(searched.found, reads)
    except TimeoutError:
        logger.warning("news_fact_research_timed_out", provider=provider, found=len(searched.found))
    except Exception as error:
        unreached = "search_failed"
        logger.warning("news_fact_research_failed", error_type=type(error).__name__)
    gaps.extend(searched.gaps)
    gaps.extend(
        NewsFactGap(claim=lookup.claim.id, source=lookup.source.key, reason=unreached)
        for lookup in lookups[searched.settled :]
    )
    documents: list[NewsFactDocument] = []
    for index, page in enumerate(searched.found):
        document = _document(page, first_number + len(documents), reads.passages.get(index, ()))
        if document is None:
            gaps.append(
                NewsFactGap(
                    claim=page.lookup.claim.id, source=page.lookup.source.key, reason="no_result"
                )
            )
        else:
            documents.append(document)
    # No search answered at all: the service could not be read, which « empty » would hide.
    unavailable = not documents and searched.made > 0 and searched.answered == 0
    return NewsFactReading(
        NewsFactResearch(
            status="used" if documents else ("unavailable" if unavailable else "empty"),
            provider=provider,
            searched_at=datetime.now(UTC),
            searches=searched.made,
            documents=tuple(documents),
            gaps=tuple(sorted(gaps, key=lambda gap: (gap.claim, gap.source))),
        ),
        failed=unavailable,
        duration_ms=int((perf_counter() - started) * 1000),
        pages_asked=reads.asked,
        pages_opened=reads.opened,
    )


async def file_fact_research(reading: NewsFactReading, *, owner: UUID, run_id: str) -> None:
    """File the research in the consultation register, under the act's run.

    Two capabilities: the search service, and the public fetcher that read the closest
    pages (the web-fetch capability the assistant's own tool is). A research that searched
    nothing (no search offered) opened nothing and files nothing; pages asked of which none
    could be read are filed as unreadable, never as an empty read (ADR-292).

    Args:
        reading: What the research became.
        owner: Whose act read it.
        run_id: The run the consultation belongs to.
    """
    provider = reading.research.provider
    if provider is None or reading.research.searches == 0:
        return
    opened: list[str] = [provider]
    failed: list[str] = [provider] if reading.failed else []
    if reading.pages_asked:
        opened.append(NEWS_PAGE_SECTION)
        if not reading.pages_opened:
            failed.append(NEWS_PAGE_SECTION)
    async with consultation_collector(run_id):
        record_surface_consultations(
            surface=NEWS_MANUAL_SURFACE,
            user_id=owner,
            run_id=run_id,
            opened=opened,
            failed=failed,
            duration_ms=reading.duration_ms,
        )
