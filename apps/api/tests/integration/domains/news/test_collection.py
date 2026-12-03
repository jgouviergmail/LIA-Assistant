"""Collection separates committed SQL work from public HTTP waits and failures."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.news.collection import collect_due_news
from src.domains.news.collection_repository import NewsCollectionRepository
from src.domains.news.contracts import NewsSourceState
from src.domains.news.models import NewsArticle, NewsPreferences, NewsSource
from src.domains.news.sources_service import NewsSourcesService
from src.infrastructure.web_content.fetch import FetchOutcome, FetchResult
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW, candidate

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "result, expected",
    [
        (
            FetchResult(FetchOutcome.NOT_MODIFIED, "https://example.org/rss.xml", 304),
            NewsSourceState.DEGRADED,
        ),
        (
            FetchResult(FetchOutcome.HTTP_ERROR, "https://example.org/rss.xml", 410),
            NewsSourceState.EXPIRED,
        ),
        (FetchResult(FetchOutcome.BLOCKED, "https://example.org/rss.xml"), NewsSourceState.BLOCKED),
        (
            FetchResult(FetchOutcome.TOO_LARGE, "https://example.org/rss.xml"),
            NewsSourceState.UNSUPPORTED,
        ),
        (
            FetchResult(FetchOutcome.OK, "https://example.org/rss.xml", 200, b"<rss>malformed"),
            NewsSourceState.UNSUPPORTED,
        ),
        (
            FetchResult(
                FetchOutcome.OK,
                "https://example.org/rss.xml",
                200,
                b'<rss version="2.0"><channel><title>Empty</title></channel></rss>',
            ),
            NewsSourceState.EMPTY,
        ),
        (
            FetchResult(
                FetchOutcome.OK,
                "https://example.org/rss.xml",
                200,
                b'{"version":"https://jsonfeed.org/version/1.1","title":"Closed","expired":true,"items":[]}',
            ),
            NewsSourceState.EXPIRED,
        ),
    ],
)
async def test_empty_unsupported_blocked_expired_and_unusable_304_stay_distinct(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    result: FetchResult,
    expected: NewsSourceState,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    source_id = await subscribed(async_engine, owner)
    monkeypatch.setattr(settings, "news_enabled", True)

    async def read(work: object) -> FetchResult:
        return result

    monkeypatch.setattr("src.domains.news.collection.read_collection_source", read)
    assert (await collect_due_news(now=NOW)).attempted == 1
    async with AsyncSession(async_engine) as db:
        source = await db.get(NewsSource, source_id)
        assert source is not None and source.state == expected
        assert source.claim_token is None
        if expected not in (NewsSourceState.EMPTY, NewsSourceState.EXPIRED):
            assert source.last_success_at is None and source.next_attempt_at > NOW


async def test_one_broken_source_is_not_repeated_within_the_same_pass(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await subscribed(async_engine, owner)
    monkeypatch.setattr(settings, "news_enabled", True)
    attempts = 0

    async def broken(work: object) -> FetchResult:
        nonlocal attempts
        attempts += 1
        raise ValueError("simulated parser/transport defect")

    monkeypatch.setattr("src.domains.news.collection.read_collection_source", broken)
    report = await collect_due_news(now=NOW)
    assert attempts == report.attempted == 1
    assert report.settled == 0


async def subscribed(engine: AsyncEngine, owner: UUID, *, manual: bool = False) -> UUID:
    async with AsyncSession(engine) as db:
        db.add(
            NewsPreferences(
                user_id=owner,
                enabled=True,
                frequency_minutes=None if manual else settings.news_refresh_minutes,
            )
        )
        selected = await NewsSourcesService(db).subscribe_source(
            owner, candidate(), command_id=uuid4()
        )
        identity = selected.source_id
        await db.commit()
        return identity


async def test_blocked_http_wait_holds_no_application_transaction_and_cancellation_closes_claim(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    source_id = await subscribed(async_engine, owner)
    monkeypatch.setattr(settings, "news_enabled", True)
    entered, finish = asyncio.Event(), asyncio.Event()

    async def read(work: object) -> FetchResult:
        entered.set()
        await finish.wait()
        return FetchResult(FetchOutcome.NETWORK_ERROR, candidate().url)

    monkeypatch.setattr("src.domains.news.collection.read_collection_source", read)
    task = asyncio.create_task(collect_due_news(now=NOW))
    signal = asyncio.create_task(entered.wait())
    try:
        completed, _ = await asyncio.wait(
            (task, signal), timeout=10, return_when=asyncio.FIRST_COMPLETED
        )
        if task in completed:
            await task
        assert signal in completed, "Collection did not enter its detached network wait"
        async with AsyncSession(async_engine) as observer:
            held = await observer.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND state='idle in transaction'"
                )
            )
            assert held == 0
            source = await observer.get(NewsSource, source_id)
            assert source is not None and source.claim_token is not None
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        finish.set()
        if not signal.done():
            signal.cancel()
            with pytest.raises(asyncio.CancelledError):
                await signal
        if not task.done():
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    async with AsyncSession(async_engine) as observer:
        source = await observer.get(NewsSource, source_id)
        assert source is not None and source.claim_token is None
        assert source.last_success_at is None


async def test_304_preserves_words_and_429_never_advances_validators_or_success(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    source_id = await subscribed(async_engine, owner)
    monkeypatch.setattr(settings, "news_enabled", True)
    body = b'<rss version="2.0"><channel><title>Reports</title><link>https://example.org</link><item><guid>stable-one</guid><title>Preserved report</title></item></channel></rss>'
    responses = iter(
        [
            FetchResult(FetchOutcome.OK, candidate().url, 200, body, etag='"v1"'),
            FetchResult(FetchOutcome.NOT_MODIFIED, candidate().url, 304, etag='"v1"'),
            FetchResult(FetchOutcome.HTTP_ERROR, candidate().url, 429, retry_after="172800"),
        ]
    )

    async def read(work: object) -> FetchResult:
        return next(responses)

    monkeypatch.setattr("src.domains.news.collection.read_collection_source", read)
    for now in (NOW, NOW + timedelta(hours=2), NOW + timedelta(hours=4)):
        report = await collect_due_news(now=now)
        assert report.attempted == 1
    async with AsyncSession(async_engine) as db:
        source = await db.get(NewsSource, source_id)
        assert source is not None and source.etag == '"v1"'
        assert source.last_success_at == NOW + timedelta(hours=2)
        assert source.next_attempt_at >= NOW + timedelta(hours=52)
        assert source.state == NewsSourceState.DEGRADED
        article = await db.scalar(select(NewsArticle).where(NewsArticle.source_id == source_id))
        assert article is not None and article.last_seen_at == NOW + timedelta(hours=2)


async def test_manual_frequency_is_not_collected_and_two_workers_do_not_claim_one_source(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, manual_owner = [await commit_owner(async_engine, committed_user_ids) for _ in range(2)]
    source_id = await subscribed(async_engine, owner)
    await subscribed(async_engine, manual_owner, manual=True)
    monkeypatch.setattr(settings, "news_enabled", True)

    async def claim() -> tuple[UUID, ...]:
        async with AsyncSession(async_engine) as db:
            work = await NewsCollectionRepository(db).claim_next(now=NOW)
            await db.commit()
            return (work.claim.source_id,) if work is not None else ()

    assert sorted(len(result) for result in await asyncio.gather(claim(), claim())) == [0, 1]
    async with AsyncSession(async_engine) as db:
        source = await db.get(NewsSource, source_id)
        assert source is not None and source.claim_token is not None
