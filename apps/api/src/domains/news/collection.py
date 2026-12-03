"""Public HTTP collection, entirely outside database sessions and model execution."""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from time import monotonic
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import NEWS_SETTLE_CANCEL_ATTEMPTS, NEWS_USER_AGENT
from src.core.exceptions import AuthorizationError
from src.domains.news.collection_repository import NewsCollectionRepository, NewsCollectionWork
from src.domains.news.contracts import NewsSourceKind
from src.domains.news.robots import news_robots
from src.domains.news.sources.html_listing import parse_html_listing
from src.domains.news.sources.models import ParsedFeed
from src.domains.news.sources.parsing import parse_public_feed
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_news import (
    news_collection_fetches_total,
    news_collection_seconds,
)
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.web_content.fetch import FetchOutcome, FetchResult, fetch_public
from src.infrastructure.web_content.robots import RobotsVerdict

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class NewsPassReport:
    """Exact attempts/settlements of this bounded pass, never the number of sources in the account.

    Attributes:
        attempted: The sources this pass claimed.
        settled: How many of them it settled.
        sources: The sources it settled, in the order read.
    """

    attempted: int
    settled: int
    sources: tuple[UUID, ...] = ()


async def read_collection_source(work: NewsCollectionWork) -> FetchResult:
    """One owned client closes on success, failure and cancellation; every redirect is checked."""
    async with PinnedAsyncClient(timeout=settings.news_http_timeout_seconds) as client:
        robots = news_robots()
        verdict = await robots.verdict(client, work.url)
        if verdict != RobotsVerdict.ALLOWED:
            outcome = (
                FetchOutcome.BLOCKED
                if verdict == RobotsVerdict.DISALLOWED
                else FetchOutcome.NETWORK_ERROR
            )
            return FetchResult(outcome, work.url)

        async def allowed(hop: str) -> bool:
            return await robots.allows(client, hop)

        return await fetch_public(
            client,
            work.url,
            max_bytes=settings.news_http_max_bytes,
            etag=work.etag,
            last_modified=work.last_modified,
            user_agent=NEWS_USER_AGENT,
            may_fetch=allowed,
        )


def _parse(work: NewsCollectionWork, result: FetchResult, now: datetime) -> ParsedFeed | None:
    if result.outcome != FetchOutcome.OK:
        return None
    if work.kind == NewsSourceKind.HTML_LISTING:
        return parse_html_listing(
            result.content, source_url=result.final_url, charset=result.charset
        )
    return parse_public_feed(result.content, source_url=result.final_url, fetched_at=now)


async def _collect(work: NewsCollectionWork, *, now: datetime) -> bool:
    started = monotonic()
    try:
        try:
            async with asyncio.timeout(settings.news_collection_timeout_seconds):
                result = await read_collection_source(work)
                parsed = await asyncio.to_thread(_parse, work, result, now)
        except TimeoutError:
            result, parsed = FetchResult(FetchOutcome.NETWORK_ERROR, work.url), None
        news_collection_fetches_total.labels(outcome=result.outcome.value).inc()
        async with get_db_context() as db:
            if not settings.news_enabled:
                return False
            return await NewsCollectionRepository(db).finish(work, result, parsed, now=now)
    except AuthorizationError:
        return False
    finally:
        news_collection_seconds.observe(monotonic() - started)

        async def release() -> None:
            async with get_db_context() as db:
                await NewsCollectionRepository(db).abandon(work.claim)

        cancelled = await write_through_cancellation(
            release, attempts=NEWS_SETTLE_CANCEL_ATTEMPTS, label="news_collection_release"
        )
        if cancelled:
            raise asyncio.CancelledError


async def collect_due_news(
    *, now: datetime, automatic_owners: tuple[UUID, ...] | None = None
) -> NewsPassReport:
    """Read a bounded batch sequentially; no prefetched claim waits behind another network call.

    Args:
        now: The pass's aware instant.
        automatic_owners: The accounts whose sweep is due, or every enabled account.

    Returns:
        What the pass attempted and settled, and the sources it settled: what they brought
        is prepared for its readers in this same pass.
    """
    attempted = 0
    settled: list[UUID] = []
    visited: set[UUID] = set()
    for _ in range(settings.news_collection_batch):
        async with get_db_context() as db:
            work = await NewsCollectionRepository(db).claim_next(
                now=now,
                attempted=frozenset(visited),
                automatic_owners=automatic_owners,
            )
        if work is None:
            break
        attempted += 1
        visited.add(work.claim.source_id)
        try:
            if await _collect(work, now=now):
                settled.append(work.claim.source_id)
        except Exception:
            logger.exception("news_collection_failed", source_id=str(work.claim.source_id))
    return NewsPassReport(attempted, len(settled), tuple(settled))
