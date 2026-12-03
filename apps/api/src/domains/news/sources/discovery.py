"""Bounded discovery: published feeds first, declared HTML lists as an explicit fallback."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

from lxml import etree
from lxml import html as lxml_html

from src.core.constants import (
    NEWS_DISCOVERY_MAX_CANDIDATES_DEFAULT,
    NEWS_DISCOVERY_TIMEOUT_SECONDS_DEFAULT,
    NEWS_HTTP_MAX_BYTES_DEFAULT,
    NEWS_HTTP_TIMEOUT_SECONDS_DEFAULT,
    NEWS_USER_AGENT,
)
from src.domains.news.robots import news_robots
from src.domains.news.sources.html_listing import parse_html_listing
from src.domains.news.sources.models import ParsedFeed
from src.domains.news.sources.normalization import canonical_url
from src.domains.news.sources.parsing import parse_public_feed
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.web_content.encoding import decode_page
from src.infrastructure.web_content.fetch import FetchOutcome, FetchResult, fetch_public
from src.infrastructure.web_content.robots import RobotsCache, RobotsVerdict

_FEED_TYPES = frozenset({"application/rss+xml", "application/atom+xml", "application/feed+json"})
_CONVENTIONAL_PATHS = (
    "/feed/",
    "/rss",
    "/rss.xml",
    "/feed.xml",
    "/atom.xml",
    "/index.xml",
    "/feed.json",
)
DiscoveryStatus = Literal["ready", "multiple", "blocked", "unavailable", "unsupported", "timed_out"]


@dataclass(frozen=True, slots=True)
class DiscoveryPolicy:
    """Published limits injected from News settings at the application boundary."""

    max_candidates: int = NEWS_DISCOVERY_MAX_CANDIDATES_DEFAULT
    timeout_seconds: float = NEWS_DISCOVERY_TIMEOUT_SECONDS_DEFAULT
    request_timeout_seconds: float = NEWS_HTTP_TIMEOUT_SECONDS_DEFAULT
    max_bytes: int = NEWS_HTTP_MAX_BYTES_DEFAULT

    def __post_init__(self) -> None:
        if (
            min(
                self.max_candidates,
                self.timeout_seconds,
                self.request_timeout_seconds,
                self.max_bytes,
            )
            <= 0
        ):
            raise ValueError("Discovery limits must be positive")


@dataclass(frozen=True, slots=True)
class DiscoveryCandidate:
    """An actually read final URL and its evidence, not an unverified advertised link."""

    url: str
    feed: ParsedFeed


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    """No silent first-candidate selection; incomplete discovery states its bound."""

    status: DiscoveryStatus
    candidates: tuple[DiscoveryCandidate, ...] = ()
    attempted_candidates: int = 0
    limited: bool = False


def advertised_feeds(page: bytes, base_url: str, charset: str | None = None) -> tuple[str, ...]:
    """Read declared feed links; an HTML base tag cannot change the approved origin implicitly."""
    try:
        tree = lxml_html.fromstring(decode_page(page, charset))
    except etree.ParserError, etree.XMLSyntaxError, ValueError:
        return ()
    urls: dict[str, None] = {}
    for link in tree.iter("link"):
        if "alternate" not in (link.get("rel") or "").lower().split():
            continue
        if (link.get("type") or "").lower().split(";", 1)[0].strip() not in _FEED_TYPES:
            continue
        url = canonical_url(link.get("href") or "", base_url)
        if url:
            urls[url] = None
    return tuple(urls)


async def _read(
    client: PinnedAsyncClient, robots: RobotsCache, url: str, policy: DiscoveryPolicy
) -> FetchResult:
    verdict = await robots.verdict(client, url)
    if verdict is not RobotsVerdict.ALLOWED:
        return FetchResult(
            (
                FetchOutcome.BLOCKED
                if verdict is RobotsVerdict.DISALLOWED
                else FetchOutcome.NETWORK_ERROR
            ),
            url,
        )

    async def allowed(hop: str) -> bool:
        return canonical_url(hop, hop) is not None and await robots.allows(client, hop)

    return await fetch_public(
        client, url, max_bytes=policy.max_bytes, user_agent=NEWS_USER_AGENT, may_fetch=allowed
    )


async def _candidate(
    client: PinnedAsyncClient, robots: RobotsCache, url: str, policy: DiscoveryPolicy
) -> DiscoveryCandidate | None:
    result = await _read(client, robots, url, policy)
    if result.outcome is not FetchOutcome.OK:
        return None
    parsed = await asyncio.to_thread(
        parse_public_feed, result.content, source_url=result.final_url, fetched_at=datetime.now(UTC)
    )
    return DiscoveryCandidate(result.final_url, parsed) if parsed.valid else None


def _finished(found: list[DiscoveryCandidate], attempts: int, limited: bool) -> DiscoveryResult:
    unique = {candidate.url: candidate for candidate in found}
    status: DiscoveryStatus = "multiple" if len(unique) > 1 else "ready"
    return DiscoveryResult(status, tuple(unique.values()), attempts, limited)


async def _discover(
    client: PinnedAsyncClient, address: str, policy: DiscoveryPolicy, robots: RobotsCache
) -> DiscoveryResult:
    initial = await _read(client, robots, address, policy)
    if initial.outcome is not FetchOutcome.OK:
        return DiscoveryResult(
            "blocked" if initial.outcome is FetchOutcome.BLOCKED else "unavailable"
        )
    parsed = await asyncio.to_thread(
        parse_public_feed,
        initial.content,
        source_url=initial.final_url,
        fetched_at=datetime.now(UTC),
    )
    if parsed.valid:
        return DiscoveryResult("ready", (DiscoveryCandidate(initial.final_url, parsed),))
    advertised = await asyncio.to_thread(
        advertised_feeds, initial.content, initial.final_url, initial.charset
    )
    parts = urlsplit(initial.final_url)
    conventional = tuple(
        f"{parts.scheme}://{parts.netloc}{path}"
        for path in _CONVENTIONAL_PATHS
        if f"{parts.scheme}://{parts.netloc}{path}" not in advertised
    )
    attempts = 0
    for group in (advertised, conventional):
        found: list[DiscoveryCandidate] = []
        remaining = max(0, policy.max_candidates - attempts)
        limited = len(group) > remaining
        for url in group[:remaining]:
            attempts += 1
            candidate = await _candidate(client, robots, url, policy)
            if candidate:
                found.append(candidate)
        if found:
            return _finished(found, attempts, limited)
        if limited:
            return DiscoveryResult("unsupported", attempted_candidates=attempts, limited=True)
    listing = await asyncio.to_thread(
        parse_html_listing, initial.content, source_url=initial.final_url, charset=initial.charset
    )
    if listing.valid:
        return DiscoveryResult("ready", (DiscoveryCandidate(initial.final_url, listing),), attempts)
    return DiscoveryResult("unsupported", attempted_candidates=attempts)


async def discover_source(address: str, *, policy: DiscoveryPolicy) -> DiscoveryResult:
    """Verify a requested public source within one deadline; the caller persists its receipt.

    Args:
        address: User-supplied public address. No credentials or private URL is admitted.
        policy: Published request, byte and elapsed-time ceilings.

    Returns:
        Every verified candidate or an explicit bounded failure. Cancellation propagates.
    """
    url = canonical_url(address, address)
    if url is None:
        return DiscoveryResult("blocked")
    try:
        async with asyncio.timeout(policy.timeout_seconds):
            async with PinnedAsyncClient(timeout=policy.request_timeout_seconds) as client:
                return await _discover(client, url, policy, news_robots())
    except TimeoutError:
        return DiscoveryResult("timed_out", limited=True)
