"""The watch list on real PostgreSQL (Media, lot G): exact, idempotent, bounded under races.

The ceiling is counted under the account's advisory lock in the keep's own transaction:
two keeps racing for the last place leave one film kept and one refused, never the list
past its ceiling. The row is the person's own: it leaves with their account (FK CASCADE).
"""

from __future__ import annotations

import asyncio
from datetime import date
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.media import watchlist
from src.domains.media.models import MediaWatchlistItem
from src.domains.media.watchlist import (
    FilmSnapshot,
    WatchlistFull,
    drop_film,
    keep_film,
    kept_ids,
    read_page,
)
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


def _film(tmdb_id: int) -> FilmSnapshot:
    return FilmSnapshot(
        tmdb_id=tmdb_id,
        title=f"Film {tmdb_id}",
        original_title=None,
        release_date=date(2024, 2, 28),
        poster_path="/poster.jpg",
    )


async def _keep(engine: AsyncEngine, user: UUID, tmdb_id: int) -> MediaWatchlistItem:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        item = await keep_film(db, user, _film(tmdb_id))
        await db.commit()
    return item


async def _count(engine: AsyncEngine, user: UUID) -> int:
    async with AsyncSession(engine) as db:
        held = await db.scalar(
            select(func.count())
            .select_from(MediaWatchlistItem)
            .where(MediaWatchlistItem.user_id == user)
        )
    return int(held or 0)


async def test_a_film_is_kept_once_and_read_newest_first_with_the_exact_total(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    first = await _keep(async_engine, owner, 10)
    await _keep(async_engine, owner, 20)
    await _keep(async_engine, owner, 30)

    again = await _keep(async_engine, owner, 10)

    assert again.id == first.id
    async with AsyncSession(async_engine) as db:
        page, total = await read_page(db, owner, offset=0, limit=2)
        past_the_end, total_after = await read_page(db, owner, offset=9, limit=2)
        ids = await kept_ids(db, owner)
    assert [item.tmdb_id for item in page] == [30, 20]
    assert total == 3
    assert (past_the_end, total_after) == ([], 3)
    assert ids == [30, 20, 10]


async def test_dropping_a_film_takes_it_out_and_dropping_it_again_is_no_error(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _keep(async_engine, owner, 10)

    async with AsyncSession(async_engine) as db:
        held = await drop_film(db, owner, 10)
        held_again = await drop_film(db, owner, 10)
        await db.commit()

    assert (held, held_again) == (True, False)
    assert await _count(async_engine, owner) == 0


async def test_two_keeps_racing_for_the_last_place_leave_the_list_at_its_ceiling(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(watchlist, "MEDIA_WATCHLIST_MAX", 3)
    owner = await commit_owner(async_engine, committed_user_ids)
    await _keep(async_engine, owner, 1)
    await _keep(async_engine, owner, 2)

    outcomes = await asyncio.gather(
        _keep(async_engine, owner, 3), _keep(async_engine, owner, 4), return_exceptions=True
    )

    refused = [outcome for outcome in outcomes if isinstance(outcome, WatchlistFull)]
    kept = [outcome for outcome in outcomes if isinstance(outcome, MediaWatchlistItem)]
    assert (len(kept), len(refused)) == (1, 1)
    assert await _count(async_engine, owner) == 3


async def test_a_film_already_kept_is_answered_even_at_the_ceiling(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(watchlist, "MEDIA_WATCHLIST_MAX", 1)
    owner = await commit_owner(async_engine, committed_user_ids)
    first = await _keep(async_engine, owner, 1)

    again = await _keep(async_engine, owner, 1)

    assert again.id == first.id
    with pytest.raises(WatchlistFull):
        await _keep(async_engine, owner, 2)


async def test_the_list_leaves_with_its_account(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _keep(async_engine, owner, 10)

    async with AsyncSession(async_engine) as db:
        await db.execute(delete(User).where(User.id == owner))
        await db.commit()

    assert await _count(async_engine, owner) == 0


async def test_two_keeps_of_one_film_racing_leave_one_row(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)

    first, second = await asyncio.gather(
        _keep(async_engine, owner, 7), _keep(async_engine, owner, 7)
    )

    assert first.id == second.id
    assert await _count(async_engine, owner) == 1


async def test_the_table_itself_refuses_a_film_kept_twice(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    await _keep(async_engine, owner, 7)

    # Past the service's door, the unique typed-work constraint still refuses a duplicate film.
    async with AsyncSession(async_engine) as db:
        db.add(MediaWatchlistItem(user_id=owner, tmdb_id=7, title="Film 7"))
        with pytest.raises(IntegrityError, match="uq_media_watchlist_work"):
            await db.commit()
