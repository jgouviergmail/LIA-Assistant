"""Mixed work identities, shared quota and legacy film readers on real PostgreSQL."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.media import watchlist
from src.domains.media.models import MediaPreferences, MediaWatchlistItem
from src.domains.media.watchlist import (
    WatchlistFull,
    claim_airing,
    drop_work,
    keep_work,
    kept_for_alerts,
    kept_ids,
    kept_work_refs,
    read_work_page,
)
from src.domains.media.works import WorkKind, WorkRef, WorkSnapshot
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


def work(kind: WorkKind, identifier: int = 42) -> WorkSnapshot:
    return WorkSnapshot(ref=WorkRef(kind=kind, tmdb_id=identifier), title=f"{kind} {identifier}")


async def keep(engine: AsyncEngine, user: UUID, snapshot: WorkSnapshot) -> MediaWatchlistItem:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        result = await keep_work(db, user, snapshot)
        await db.commit()
        return result


async def test_same_number_and_two_accounts_never_alias(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    a = await commit_owner(async_engine, committed_user_ids)
    b = await commit_owner(async_engine, committed_user_ids)
    film = await keep(async_engine, a, work("movie"))
    series = await keep(async_engine, a, work("tv"))
    peer = await keep(async_engine, b, work("tv"))
    assert len({film.id, series.id, peer.id}) == 3
    async with AsyncSession(async_engine) as db:
        assert await kept_ids(db, a) == []
        assert set(await kept_work_refs(db, a)) == {work("movie").ref, work("tv").ref}
        assert await drop_work(db, a, work("tv").ref)
        assert not await drop_work(db, a, work("tv").ref)
        await db.commit()
        assert await kept_work_refs(db, a) == [work("movie").ref]
        assert await kept_work_refs(db, b) == [work("tv").ref]


async def test_mixed_race_shares_one_quota_and_duplicate_at_full_is_idempotent(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(watchlist, "MEDIA_WATCHLIST_MAX", 2)
    owner = await commit_owner(async_engine, committed_user_ids)
    first = await keep(async_engine, owner, work("movie", 1))
    outcomes = await asyncio.gather(
        keep(async_engine, owner, work("movie")),
        keep(async_engine, owner, work("tv")),
        return_exceptions=True,
    )
    assert sum(isinstance(row, MediaWatchlistItem) for row in outcomes) == 1
    assert sum(isinstance(row, WatchlistFull) for row in outcomes) == 1
    assert (await keep(async_engine, owner, work("movie", 1))).id == first.id
    async with AsyncSession(async_engine) as db:
        _, total = await read_work_page(db, owner, kind=None, offset=0, limit=1)
        assert total == watchlist.MEDIA_WATCHLIST_MAX


async def test_film_alerts_refuse_series_even_when_the_caller_supplies_the_row_id(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        film = await keep_work(db, owner, work("movie"), scope="cinema")
        await db.commit()
    series = await keep(async_engine, owner, work("tv"))
    now = datetime.now(UTC)
    async with AsyncSession(async_engine) as db:
        db.add(MediaPreferences(user_id=owner, airing_alerts=True))
        await db.flush()
        assert [row.id for row in await kept_for_alerts(db, owner)] == [film.id]
        assert not await claim_airing(
            db, item_id=series.id, user_id=owner, start=now, day_start=now - timedelta(hours=1)
        )
        assert await claim_airing(
            db, item_id=film.id, user_id=owner, start=now, day_start=now - timedelta(hours=1)
        )
        await db.commit()


async def test_empty_page_and_total_use_one_statement_and_rollback_keeps_records(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await keep(async_engine, owner, work("tv"))
    statements: list[str] = []

    def capture(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        many: bool,
    ) -> None:
        statements.append(statement)

    async with AsyncSession(async_engine) as db:
        event.listen(async_engine.sync_engine, "before_cursor_execute", capture)
        try:
            assert await read_work_page(db, owner, kind="tv", offset=100, limit=10) == ([], 1)
        finally:
            event.remove(async_engine.sync_engine, "before_cursor_execute", capture)
        assert len(statements) == 1
        await drop_work(db, owner, work("tv").ref)
        await db.rollback()
        assert await kept_work_refs(db, owner) == [work("tv").ref]


async def test_cinema_and_stream_keep_and_remove_the_same_film_independently(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """Membership is the person's choice of list, never the film's kind alone."""
    owner = await commit_owner(async_engine, committed_user_ids)
    snapshot = work("movie")
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        cinema = await keep_work(db, owner, snapshot, scope="cinema")
        await db.commit()
        assert await kept_work_refs(db, owner, scope="stream") == []
        stream = await keep_work(db, owner, snapshot, scope="stream")
        await db.commit()
        assert cinema.id != stream.id
        assert await drop_work(db, owner, snapshot.ref, scope="stream")
        await db.commit()
        assert await kept_ids(db, owner) == [42]
        assert await kept_work_refs(db, owner, scope="stream") == []


async def test_a_full_cinema_list_does_not_spend_stream_places(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(watchlist, "MEDIA_WATCHLIST_MAX", 1)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await keep_work(db, owner, work("movie"), scope="cinema")
        await db.commit()
        await keep_work(db, owner, work("movie"), scope="stream")
        await db.commit()
        with pytest.raises(WatchlistFull):
            await keep_work(db, owner, work("tv"), scope="stream")
        await db.rollback()
        assert await kept_ids(db, owner) == [42]
