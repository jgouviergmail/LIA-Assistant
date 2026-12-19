"""The feed's entries on real PostgreSQL: first date kept, removal, isolation, purge (ADR-422)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.feed.constants import FeedKind
from src.domains.feed.repository import FeedEntryRepository
from src.domains.feed.schemas import FeedEntryRef
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_T0 = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
_KEYS = [(FeedKind.EMAIL, "gmail:b:1"), (FeedKind.NEWS, "a1")]


async def _register(
    engine: AsyncEngine, user: UUID, keys: list[tuple[FeedKind, str]], at: datetime
) -> None:
    async with AsyncSession(engine) as db:
        await FeedEntryRepository(db).register(user, keys, at)
        await db.commit()


async def _states(
    engine: AsyncEngine, user: UUID
) -> dict[tuple[FeedKind, str], tuple[datetime, datetime | None]]:
    async with AsyncSession(engine) as db:
        found = await FeedEntryRepository(db).states(user, _KEYS + [(FeedKind.SMS, "s1")])
    return {key: (state.added_at, state.dismissed_at) for key, state in found.items()}


async def test_the_first_date_an_update_met_a_card_is_kept(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    await _register(async_engine, user, _KEYS, _T0)
    await _register(async_engine, user, _KEYS + [(FeedKind.SMS, "s1")], _T0 + timedelta(hours=1))
    states = await _states(async_engine, user)
    assert states[(FeedKind.EMAIL, "gmail:b:1")] == (_T0, None)
    assert states[(FeedKind.SMS, "s1")] == (_T0 + timedelta(hours=1), None)


async def test_two_concurrent_updates_date_a_card_once(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    await asyncio.gather(
        _register(async_engine, user, _KEYS, _T0),
        _register(async_engine, user, list(reversed(_KEYS)), _T0 + timedelta(seconds=1)),
    )
    states = await _states(async_engine, user)
    dates = {states[key][0] for key in _KEYS}
    assert len(states) == 2
    assert dates <= {_T0, _T0 + timedelta(seconds=1)}
    # Whatever the winner, reading again gives the same date: one row per card.
    assert await _states(async_engine, user) == states


async def test_updates_registering_many_keys_in_opposite_orders_never_deadlock(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # Measured before the canonical order: two writers inserting one pair of keys in opposite
    # orders deadlocked on the unique index about one run in four. With hundreds of keys
    # and several rounds, the old code deadlocks on every run.
    user = await commit_owner(async_engine, committed_user_ids)
    for round_index in range(4):
        keys = [(FeedKind.NEWS, f"r{round_index}-{index:03d}") for index in range(300)]
        await asyncio.gather(
            _register(async_engine, user, keys, _T0),
            _register(async_engine, user, list(reversed(keys)), _T0),
        )
    async with AsyncSession(async_engine) as db:
        every = [(FeedKind.NEWS, f"r{r}-{i:03d}") for r in range(4) for i in range(300)]
        assert len(await FeedEntryRepository(db).states(user, every)) == 1200


async def test_a_removal_is_idempotent_and_a_restore_brings_the_card_back(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    await _register(async_engine, user, _KEYS, _T0)
    ref = FeedEntryRef(kind=FeedKind.NEWS, item_key="a1")
    async with AsyncSession(async_engine) as db:
        repository = FeedEntryRepository(db)
        assert await repository.dismiss(user, ref, _T0 + timedelta(minutes=1)) is True
        assert await repository.dismiss(user, ref, _T0 + timedelta(minutes=9)) is True
        await db.commit()
    assert (await _states(async_engine, user))[(FeedKind.NEWS, "a1")][1] == _T0 + timedelta(
        minutes=1
    )
    async with AsyncSession(async_engine) as db:
        repository = FeedEntryRepository(db)
        assert await repository.dismissed_keys(user) == {(FeedKind.NEWS, "a1")}
        assert await repository.restore(user, ref) is True
        await db.commit()
    assert (await _states(async_engine, user))[(FeedKind.NEWS, "a1")][1] is None


async def test_one_account_never_reaches_another_s_entries(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    await _register(async_engine, owner, _KEYS, _T0)
    ref = FeedEntryRef(kind=FeedKind.NEWS, item_key="a1")
    async with AsyncSession(async_engine) as db:
        repository = FeedEntryRepository(db)
        assert await repository.dismiss(stranger, ref, _T0) is False
        assert await repository.restore(stranger, ref) is False
        assert await repository.states(stranger, _KEYS) == {}
        await db.commit()
    assert (await _states(async_engine, owner))[(FeedKind.NEWS, "a1")][1] is None


async def test_the_purge_takes_only_the_account_s_old_entries(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    await _register(async_engine, owner, [(FeedKind.EMAIL, "gmail:b:1")], _T0 - timedelta(days=40))
    await _register(async_engine, owner, [(FeedKind.NEWS, "a1")], _T0)
    await _register(async_engine, other, [(FeedKind.EMAIL, "gmail:b:1")], _T0 - timedelta(days=40))
    async with AsyncSession(async_engine) as db:
        purged = await FeedEntryRepository(db).purge_before(owner, _T0 - timedelta(days=35))
        await db.commit()
    assert purged == 1
    assert set(await _states(async_engine, owner)) == {(FeedKind.NEWS, "a1")}
    async with AsyncSession(async_engine) as db:
        kept = await FeedEntryRepository(db).states(other, [(FeedKind.EMAIL, "gmail:b:1")])
    assert set(kept) == {(FeedKind.EMAIL, "gmail:b:1")}


async def test_registering_nothing_writes_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    await _register(async_engine, user, [], _T0)
    assert await _states(async_engine, user) == {}
