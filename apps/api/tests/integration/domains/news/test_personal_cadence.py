"""Independent account cadences are committed before work, with disjoint concurrent readers."""

import asyncio
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_SWEEP_SECONDS_MIN
from src.domains.news.cadence import take_due_accounts
from src.domains.news.collection import NewsPassReport
from src.domains.news.collection_repository import NewsCollectionRepository
from src.domains.news.models import NewsPreferences, NewsSource
from src.domains.news.sources_service import NewsSourcesService
from src.infrastructure.scheduler import news as news_scheduler
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


async def test_two_ticks_advance_disjoint_accounts_and_follow_each_personal_interval(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    first, second = [await commit_owner(async_engine, committed_user_ids) for _ in range(2)]
    short = NEWS_SWEEP_SECONDS_MIN
    async with AsyncSession(async_engine) as db:
        db.add_all(
            [
                NewsPreferences(user_id=first, enabled=True, sweep_seconds=short),
                NewsPreferences(user_id=second, enabled=True, sweep_seconds=short * 2),
            ]
        )
        await db.commit()

    async def tick() -> tuple[UUID, ...]:
        async with AsyncSession(async_engine) as db:
            result = await take_due_accounts(db, now=NOW, limit=1)
            await db.commit()
            return result

    batches = await asyncio.gather(tick(), tick())
    assert {owner for batch in batches for owner in batch} == {first, second}
    assert [len(batch) for batch in batches] == [1, 1]
    async with AsyncSession(async_engine) as db:
        assert await take_due_accounts(db, now=NOW, limit=2) == ()
        assert await take_due_accounts(db, now=NOW + timedelta(seconds=short), limit=2) == (first,)
        await db.rollback()
        # A rolled back cursor is immediately resumable, with no claimed external effect.
        assert await take_due_accounts(db, now=NOW + timedelta(seconds=short), limit=2) == (first,)
        await db.commit()
        assert set(
            await take_due_accounts(db, now=NOW + timedelta(seconds=short * 2), limit=2)
        ) == {first, second}


async def test_a_manual_source_refresh_bypasses_the_automatic_account_cohort(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await person(db_session)
    db_session.add(
        NewsPreferences(
            user_id=owner.id, enabled=True, frequency_minutes=settings.news_refresh_minutes
        )
    )
    subscription = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    repository = NewsCollectionRepository(db_session)
    assert await repository.claim_next(now=NOW, automatic_owners=()) is None
    source = await db_session.get(NewsSource, subscription.source_id)
    assert source is not None
    source.manual_requested_by, source.manual_requested_at = owner.id, NOW
    await db_session.flush()
    work = await repository.claim_next(now=NOW, automatic_owners=())
    assert work is not None and work.claim.source_id == source.id


async def test_scheduler_passes_one_committed_cohort_to_every_automatic_producer(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        db.add(NewsPreferences(user_id=owner, enabled=True))
        await db.commit()
    received: list[tuple[UUID, ...]] = []

    async def observe(*, now: datetime, owners: tuple[UUID, ...]) -> None:
        received.append(owners)
        assert owners == (owner,)
        async with AsyncSession(async_engine) as observer:
            assert (
                await observer.scalar(
                    select(NewsPreferences.last_sweep_at).where(NewsPreferences.user_id == owner)
                )
                == now
            )
            held = await observer.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                    "AND pid<>pg_backend_pid() AND state='idle in transaction'"
                )
            )
            assert held == 0

    async def collect(*, now: datetime, automatic_owners: tuple[UUID, ...]) -> NewsPassReport:
        await observe(now=now, owners=automatic_owners)
        return NewsPassReport(0, 0)

    monkeypatch.setattr(news_scheduler, "collect_due_news", collect)
    monkeypatch.setattr(news_scheduler, "prepare_news_metadata", observe)

    async def label(*, now: datetime, owners: tuple[UUID, ...], file_run: object) -> None:
        # The labelling pass is handed the register's door by the composition, never its own.
        assert file_run is news_scheduler.file_label_run
        await observe(now=now, owners=owners)

    monkeypatch.setattr(news_scheduler, "prepare_news_assists", observe)
    monkeypatch.setattr(news_scheduler, "label_news_articles", label)
    await news_scheduler.run_news_collection()
    assert received == [(owner,)] * 4
