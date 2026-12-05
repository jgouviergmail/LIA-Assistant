"""Expiry removes feed words, preserves copies and cannot renew old publisher identities."""

from datetime import datetime, timedelta
from email.utils import format_datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.news.library import NewsLibrary
from src.domains.news.lifecycle import expire_articles, purge_source_commands, purge_tombstones
from src.domains.news.models import (
    NewsArticle,
    NewsArticleRevision,
    NewsPreferences,
    NewsSource,
    NewsSourceCommand,
)
from src.domains.news.repository import NewsRepository
from src.domains.news.sources.discovery import DiscoveryCandidate
from src.domains.news.sources.parsing import parse_public_feed
from src.domains.news.sources_service import NewsSourcesService
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


async def test_expired_creation_receipts_are_removed_without_erasing_the_subscription(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    subscription = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    receipt = await db_session.scalar(
        select(NewsSourceCommand).where(NewsSourceCommand.user_id == owner.id)
    )
    assert receipt is not None
    receipt.expires_at = NOW
    await db_session.flush()
    assert await purge_source_commands(db_session, now=NOW - timedelta(seconds=1)) == 0
    assert await purge_source_commands(db_session, now=NOW) == 1
    assert (
        await NewsSourcesService(db_session).subscribe_source(
            owner.id, candidate(), command_id=uuid4()
        )
    ).id == subscription.id


async def test_expiry_erases_words_without_resurrecting_a_repeated_item(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    source = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(source.source_id, now=NOW)
    assert claim is not None
    ingested = await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)
    copy = await NewsLibrary(db_session).save_article(owner.id, ingested.revisions[0])
    later = NOW + timedelta(days=settings.news_retention_days, seconds=1)
    assert await expire_articles(db_session, now=later) == 1
    assert await db_session.scalar(select(func.count()).select_from(NewsArticleRevision)) == 0
    assert (await NewsLibrary(db_session).read_saved(owner.id, copy.id)).title == "First report"
    claim = await repo.claim_source(source.source_id, now=later)
    assert claim is not None
    again = await repo.apply_article_batch(claim, candidate().feed, fetched_at=later)
    assert again.revisions == () and again.created == 0
    assert await db_session.scalar(select(func.count()).select_from(NewsArticleRevision)) == 0
    article = await db_session.get(NewsArticle, ingested.revisions[0].article_id)
    assert article is not None and article.first_seen_at == NOW
    assert article.last_seen_at == later and article.current_revision_id is None


async def test_tombstones_need_expiry_absence_and_a_successful_recent_source_read(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    source = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(source.source_id, now=NOW)
    assert claim is not None
    await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)
    expires = NOW + timedelta(days=settings.news_retention_days)
    assert await expire_articles(db_session, now=expires) == 1
    later = expires + timedelta(days=settings.news_tombstone_days, seconds=1)
    assert await purge_tombstones(db_session, now=later) == 0  # blind source
    technical = await db_session.get(NewsSource, source.source_id)
    assert technical is not None
    technical.last_success_at = later
    await db_session.flush()
    assert await purge_tombstones(db_session, now=later) == 1
    assert await db_session.scalar(select(func.count()).select_from(NewsArticle)) == 0


def _dated_feed(items: list[tuple[str, datetime | None]]) -> DiscoveryCandidate:
    """A feed whose items carry the publication instants given, or none."""
    entries = "".join(
        f"<item><guid>{guid}</guid><title>Report {guid}</title>"
        "<description>A report the source published.</description>"
        + (f"<pubDate>{format_datetime(at)}</pubDate>" if at is not None else "")
        + "</item>"
        for guid, at in items
    )
    body = (
        '<rss version="2.0"><channel><title>Archive</title><link>https://example.org</link>'
        f"{entries}</channel></rss>"
    ).encode()
    url = "https://example.org/archive"
    return DiscoveryCandidate(url, parse_public_feed(body, source_url=url, fetched_at=NOW))


async def test_an_item_published_before_every_horizon_is_never_created(
    db_session: AsyncSession,
) -> None:
    """A source's archive is no news: never shown, translated nor judged (amendment (n)).

    Measured in production (2026-12-03): one feed listed its 1,442 items back to 2015, and
    every one of them was translated and judged, 769 published more than a year before.
    """
    owner = await person(db_session)
    horizon = timedelta(days=settings.news_retention_days)
    feed = _dated_feed(
        [
            ("recent", NOW - timedelta(days=1)),
            ("archive", NOW - horizon - timedelta(days=1)),
            ("undated", None),
        ]
    )
    source = await NewsSourcesService(db_session).subscribe_source(
        owner.id, feed, command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(source.source_id, now=NOW)
    assert claim is not None

    ingested = await repo.apply_article_batch(claim, feed.feed, fetched_at=NOW)

    # The recent item and the one whose source gives no date; never the archive.
    assert ingested.created == 2
    assert await db_session.scalar(select(func.count()).select_from(NewsArticle)) == 2

    # A subscriber who keeps articles longer brings the archive within the horizon.
    db_session.add(
        NewsPreferences(user_id=owner.id, retention_days=settings.news_retention_days * 2)
    )
    later = NOW + timedelta(minutes=1)
    claim = await repo.claim_source(source.source_id, now=later)
    assert claim is not None
    again = await repo.apply_article_batch(claim, feed.feed, fetched_at=later)
    assert again.created == 1
    assert await db_session.scalar(select(func.count()).select_from(NewsArticle)) == 3


async def test_expiry_skips_a_copy_in_flight_then_erases_only_the_original(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        source = await NewsSourcesService(db).subscribe_source(
            owner, candidate(), command_id=uuid4()
        )
        repo = NewsRepository(db)
        claim = await repo.claim_source(source.source_id, now=NOW)
        assert claim is not None
        reference = (
            await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)
        ).revisions[0]
        await db.commit()
    later = NOW + timedelta(days=settings.news_retention_days, seconds=1)
    async with AsyncSession(async_engine) as copying, AsyncSession(async_engine) as purging:
        copy = await NewsLibrary(copying).save_article(owner, reference)
        identity = copy.id
        assert await expire_articles(purging, now=later) == 0
        await purging.commit()
        await copying.commit()
        assert await expire_articles(purging, now=later) == 1
        await purging.commit()
        assert (await NewsLibrary(copying).read_saved(owner, identity)).title == "First report"
