"""The public research of an explanation: a few bounded searches of the article's own title.

« Explain » reads the article, then what the public web says around its SUBJECT (owner,
2026-12-02): what other publications report, the subject's background, where it may lead —
one search per angle (`core/i18n_news_research`), run one after the other under one wait.
The searches are the SERVER's, made before the paid plan is frozen: the person's own Brave key
when they connected one, else the instance's search (ADR-382), else none. Their links travel
with the act as excerpts — no page is fetched — and are untrusted words like the article's.

Research no angle of which answered is said « unavailable », one that found nothing « empty »,
and an instance that offers no search « disabled » (ADR-292): the explanation is then written
without public pages, and says so. An angle that fails leaves the others their pages. No
database session spans the network wait (ADR-304), and the capability used is filed in the
consultation register under the act's own run (ADR-263).
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from urllib.parse import urlsplit
from uuid import UUID

import structlog
from pydantic import BaseModel, Field, ValidationError

from src.core.constants import (
    BRAVE_SEARCH_MAX_QUERY_CHARS,
    BRAVE_SEARCH_MAX_QUERY_WORDS,
    NEWS_AI_WEB_EXCERPT_MAX_CHARS,
    NEWS_AI_WEB_RESULTS_ASKED,
    NEWS_AI_WEB_SEARCH_SECONDS,
    NEWS_AI_WEB_SOURCES_MAX,
    NEWS_AI_WEB_SOURCES_PER_ANGLE,
    NEWS_AI_WEB_TITLE_MAX_CHARS,
)
from src.core.exceptions import AuthorizationError
from src.core.i18n_news_research import NEWS_RESEARCH_ANGLES, NewsResearchAngle, research_words
from src.domains.connectors.clients.brave_search_client import BraveSearchClient
from src.domains.connectors.clients.normalizers.html_text import html_to_text
from src.domains.connectors.instance_search import WebLink, search_instance
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.service import ConnectorService
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.news.ai.evidence import site_of
from src.domains.news.ai.schemas import (
    NewsAssistSnapshot,
    NewsWebContext,
    NewsWebProvider,
    NewsWebSource,
)
from src.domains.news.consultations import NEWS_MANUAL_SURFACE
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.database.session import get_db_context
from src.infrastructure.web_content.html import NewsBlock

logger = structlog.get_logger(__name__)

WEB_TITLE_BLOCK = "web_title"
WEB_EXCERPT_BLOCK = "web_excerpt"


@dataclass(frozen=True, slots=True)
class NewsWebReading:
    """What the search became, and what its consultation row needs.

    Attributes:
        context: The reading as it travels with the act.
        failed: Whether the service could not be read (never « found nothing »).
        duration_ms: How long the search took; zero when none was made.
    """

    context: NewsWebContext
    failed: bool = False
    duration_ms: int = 0


class _BraveItem(BaseModel):
    """Only the link data consumed from the native client."""

    title: str = Field(description="Provider title")
    url: str = Field(description="Provider address")
    description: str = Field(default="", description="Provider snippet")


class _BraveWeb(BaseModel):
    """Native web-result envelope."""

    results: list[_BraveItem] = Field(default_factory=list, description="Provider links")


class _BraveAnswer(BaseModel):
    """Native result with an optional web section."""

    web: _BraveWeb | None = Field(default=None, description="Absent when no links were found")


def search_query(title: str, angle_words: str = "") -> str | None:
    """The article's own title as a search, within the bounds every search service takes.

    Args:
        title: The title the reader sees, in their language.
        angle_words: What turns the search towards an angle; they are kept whole, the title
            gives way.

    Returns:
        The words to search, or None when the title holds none.
    """
    tail = angle_words.split()
    words = title.split()[: max(BRAVE_SEARCH_MAX_QUERY_WORDS - len(tail), 0)]
    suffix = (" " + " ".join(tail)) if tail else ""
    head = " ".join(words)[: max(BRAVE_SEARCH_MAX_QUERY_CHARS - len(suffix), 0)].strip()
    return head + suffix if head else None


async def _offer(owner: UUID) -> tuple[NewsWebProvider | None, str | None]:
    """Which search serves this person, and their key: metadata only, in a session of its own."""
    async with get_db_context() as db:
        try:
            await require_capability_fresh(db, PlatformCapability.WEB_SEARCH)
        except AuthorizationError:
            return None, None
        service = ConnectorService(db)
        if await service.is_connector_active(owner, ConnectorType.BRAVE_SEARCH):
            credentials = await service.get_api_key_credentials(owner, ConnectorType.BRAVE_SEARCH)
            if credentials is not None:
                return "brave", credentials.api_key
        if await service.is_connector_active(owner, ConnectorType.SEARXNG):
            return "searxng", None
    return None, None


async def _links(
    owner: UUID, language: str, query: str, provider: NewsWebProvider, key: str | None
) -> list[WebLink]:
    """One search through the native clients, which own their transport policy."""
    if provider == "searxng":
        return await search_instance(
            query, user_id=owner, language=language, count=NEWS_AI_WEB_RESULTS_ASKED
        )
    if key is None:
        raise ValueError("news_web_search_credentials_unavailable")
    client = BraveSearchClient(api_key=key, user_id=owner, language=language)
    try:
        answer = _BraveAnswer.model_validate(
            await client.search_or_raise(query, count=NEWS_AI_WEB_RESULTS_ASKED)
        )
        results = answer.web.results if answer.web else []
        return [WebLink(item.title, item.url, item.description, "") for item in results]
    finally:
        await client.close()


async def offered_search(owner: UUID) -> tuple[NewsWebProvider | None, str | None]:
    """Which search serves this person, for another News act that reads the public web.

    Args:
        owner: Whose act it is.

    Returns:
        The service and the person's own key for the one that takes it; none when no search
        is offered.
    """
    return await _offer(owner)


async def search_links(
    owner: UUID, language: str, query: str, provider: NewsWebProvider, key: str | None
) -> list[WebLink]:
    """One search through the door an explanation uses: same clients, same transport policy.

    Args:
        owner: Whose act it is.
        language: The reader's language.
        query: The words to search, already within the services' bounds.
        provider: The search that serves this person.
        key: Their own key, for the service that takes one.

    Returns:
        The links, best first.
    """
    return await _links(owner, language, query, provider, key)


def _same_site(host: str, site: str | None) -> bool:
    """Whether a host is a site or one of its own sub-sites (`amp.`, `m.`)."""
    return site is not None and (host == site or host.endswith(f".{site}"))


def _source(
    link: WebLink, number: int, own_site: str | None, angle: NewsResearchAngle
) -> NewsWebSource | None:
    """A link as plain bounded words.

    Left out: an address a browser could not open safely, and a page of the article's own
    publisher — an article is not its own context.
    """
    try:
        address = urlsplit(link.url)
    except ValueError:
        return None
    host = site_of(link.url)
    if address.scheme not in ("http", "https") or not host or address.username or address.password:
        return None
    if _same_site(host, own_site):
        return None
    title = html_to_text(link.title).strip()[:NEWS_AI_WEB_TITLE_MAX_CHARS].strip()
    if not title:
        return None
    excerpt = html_to_text(link.excerpt).strip()[:NEWS_AI_WEB_EXCERPT_MAX_CHARS].strip()
    blocks = (
        NewsBlock(WEB_TITLE_BLOCK, "heading", title),
        *((NewsBlock(WEB_EXCERPT_BLOCK, "paragraph", excerpt),) if excerpt else ()),
    )
    try:
        return NewsWebSource(
            id=number, url=link.url, site=host, title=title, blocks=blocks, angle=angle
        )
    except ValidationError:
        return None


def web_sources(
    found: Sequence[tuple[NewsResearchAngle, Sequence[WebLink]]],
    *,
    first_number: int,
    own_site: str | None = None,
) -> tuple[NewsWebSource, ...]:
    """The pages the research returned, angle after angle, numbered after the articles.

    Args:
        found: What each search returned, best first, in the order the searches ran.
        first_number: The local number of the first page (one past the last article's).
        own_site: The article's own publisher, whose pages are set aside; None when unknown.

    Returns:
        At most ``NEWS_AI_WEB_SOURCES_PER_ANGLE`` readable pages per angle and
        ``NEWS_AI_WEB_SOURCES_MAX`` in all; an address appears once, under the first angle
        that found it.
    """
    sources: list[NewsWebSource] = []
    seen: set[str] = set()
    for angle, links in found:
        kept = 0
        for link in links:
            if kept >= NEWS_AI_WEB_SOURCES_PER_ANGLE or len(sources) >= NEWS_AI_WEB_SOURCES_MAX:
                break
            if link.url in seen:
                continue
            source = _source(link, first_number + len(sources), own_site, angle)
            if source is not None:
                seen.add(link.url)
                sources.append(source)
                kept += 1
    return tuple(sources)


async def _research(
    queries: Sequence[tuple[NewsResearchAngle, str]],
    *,
    owner: UUID,
    language: str,
    provider: NewsWebProvider,
    key: str | None,
) -> list[tuple[NewsResearchAngle, list[WebLink]]]:
    """Run the searches one after the other, under one wait; an angle that fails is left out.

    One after the other, never together: a person's own key may allow a search a second.

    Args:
        queries: The words of each angle, in the order they run.
        owner: Whose act this is.
        language: The reader's language.
        provider: The search that serves this person.
        key: Their own key, for the service that takes one.

    Returns:
        What each search that answered returned; shorter than ``queries`` when one failed or
        the wait ended first.
    """
    found: list[tuple[NewsResearchAngle, list[WebLink]]] = []
    try:
        async with asyncio.timeout(NEWS_AI_WEB_SEARCH_SECONDS):
            for angle, query in queries:
                try:
                    found.append((angle, await _links(owner, language, query, provider, key)))
                except Exception as error:
                    # One angle's failure is a stated fact of the research, never a refusal
                    # of the act. The type, never the message: an error text can quote the
                    # query (ADR-317).
                    logger.warning(
                        "news_web_search_failed",
                        provider=provider,
                        angle=angle,
                        error_type=type(error).__name__,
                    )
    except TimeoutError:
        logger.warning(
            "news_web_search_timed_out", provider=provider, answered=len(found), asked=len(queries)
        )
    return found


async def read_web_context(
    snapshot: NewsAssistSnapshot, *, owner: UUID, language: str
) -> NewsWebReading:
    """Research the public web once for an explanation, angle after angle. Never raises.

    Args:
        snapshot: The explanation's evidence: its first article names the subject.
        owner: Whose act this is.
        language: The reader's language.

    Returns:
        The reading: used with its pages, empty, unavailable, or disabled.
    """
    provider, key = await _offer(owner)
    if provider is None:
        return NewsWebReading(NewsWebContext(status="disabled"))
    title = snapshot.evidence.documents[0].title
    queries = [
        (angle, query)
        for angle in NEWS_RESEARCH_ANGLES
        if (query := search_query(title, research_words(angle, language))) is not None
    ]
    if not queries:
        return NewsWebReading(NewsWebContext(status="empty", provider=provider))
    asked = tuple(query for _, query in queries)
    started = perf_counter()
    found = await _research(queries, owner=owner, language=language, provider=provider, key=key)
    duration_ms = int((perf_counter() - started) * 1000)
    if not found:
        # No angle answered: « could not look », never « found nothing » (ADR-292).
        return NewsWebReading(
            NewsWebContext(status="unavailable", provider=provider, query=asked[0], queries=asked),
            failed=True,
            duration_ms=duration_ms,
        )
    sources = web_sources(
        found,
        first_number=len(snapshot.evidence.documents) + 1,
        own_site=snapshot.evidence.documents[0].site,
    )
    return NewsWebReading(
        NewsWebContext(
            status="used" if sources else "empty",
            provider=provider,
            query=asked[0],
            queries=asked,
            searched_at=datetime.now(UTC),
            sources=sources,
        ),
        duration_ms=duration_ms,
    )


async def file_web_reading(reading: NewsWebReading, *, owner: UUID, run_id: str) -> None:
    """File the search in the consultation register, under the act's run. Never raises.

    A search that was not made (no search offered, no words to search) opened nothing and
    files nothing; one that failed is filed as failed.

    Args:
        reading: What the search became.
        owner: Whose act read it.
        run_id: The run the consultation belongs to.
    """
    provider = reading.context.provider
    if provider is None or reading.context.query is None:
        return
    async with consultation_collector(run_id):
        record_surface_consultations(
            surface=NEWS_MANUAL_SURFACE,
            user_id=owner,
            run_id=run_id,
            opened=[provider],
            failed=[provider] if reading.failed else [],
            duration_ms=reading.duration_ms,
        )
