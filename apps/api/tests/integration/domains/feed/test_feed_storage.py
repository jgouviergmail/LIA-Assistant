"""The feed's storage on real PostgreSQL: its entries' identity, and the person's preferences."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import FEED_DEPTH_DAYS_DEFAULT
from src.domains.feed.constants import FeedGround, FeedKind
from src.domains.feed.models import FeedEntry
from src.domains.feed.preferences import (
    FeedPreferencesUpdate,
    advance_seen,
    load_feed_preferences,
    save_feed_preferences,
)
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


async def _entry(engine: AsyncEngine, user: UUID, key: str) -> None:
    async with AsyncSession(engine) as db:
        db.add(FeedEntry(user_id=user, kind=FeedKind.EMAIL.value, item_key=key, added_at=_NOW))
        await db.commit()


async def test_one_account_has_one_entry_per_occurrence_key(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    other = await commit_owner(async_engine, committed_user_ids)
    await _entry(async_engine, user, "gmail:b:1")
    await _entry(async_engine, other, "gmail:b:1")  # another account: its own entry
    with pytest.raises(IntegrityError):
        await _entry(async_engine, user, "gmail:b:1")


async def test_the_entries_leave_with_their_account(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    await _entry(async_engine, user, "gmail:b:2")
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(User).where(User.id == user))
        await db.commit()
    committed_user_ids.remove(user)
    async with AsyncSession(async_engine) as db:
        left = await db.scalar(
            select(func.count()).select_from(FeedEntry).where(FeedEntry.user_id == user)
        )
    assert left == 0


async def test_preferences_never_chosen_read_as_defaults_and_a_change_keeps_the_rest(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        assert (await load_feed_preferences(db, user)).depth_days == FEED_DEPTH_DAYS_DEFAULT
        await save_feed_preferences(db, user, FeedPreferencesUpdate(refresh_minutes=15))
        await db.commit()
    async with AsyncSession(async_engine) as db:
        await save_feed_preferences(
            db, user, FeedPreferencesUpdate(hidden_kinds=[FeedKind.NEWS, FeedKind.EMAIL])
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        read = await load_feed_preferences(db, user)
    assert read.refresh_minutes == 15
    assert read.hidden_kinds == (FeedKind.EMAIL, FeedKind.NEWS)


async def test_a_ground_chosen_keeps_the_others_and_only_choices_are_stored(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await save_feed_preferences(
            db, user, FeedPreferencesUpdate(grounds={FeedKind.NEWS: FeedGround.GREEN})
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        await save_feed_preferences(
            db,
            user,
            FeedPreferencesUpdate(
                grounds={FeedKind.INITIATIVE: FeedGround.NONE, FeedKind.REMINDER: FeedGround.RED}
            ),
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        read = await load_feed_preferences(db, user)
        stored = await db.scalar(select(User.feed_preferences).where(User.id == user))
    assert (
        read.grounds[FeedKind.NEWS],
        read.grounds[FeedKind.INITIATIVE],
        read.grounds[FeedKind.REMINDER],
    ) == (FeedGround.GREEN, FeedGround.NONE, FeedGround.RED)
    # A default may change without overriding anyone's choice: only the choices are stored.
    assert stored is not None and stored["grounds"] == {"news": "green", "initiative": "none"}


async def test_two_concurrent_changes_lose_neither(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)

    async def change(update: FeedPreferencesUpdate) -> None:
        async with AsyncSession(async_engine) as db:
            await save_feed_preferences(db, user, update)
            await db.commit()

    await asyncio.gather(
        change(FeedPreferencesUpdate(refresh_minutes=240)),
        change(FeedPreferencesUpdate(depth_days=30)),
    )
    async with AsyncSession(async_engine) as db:
        read = await load_feed_preferences(db, user)
    assert (read.refresh_minutes, read.depth_days) == (240, 30)


async def test_the_last_card_seen_only_moves_forward_and_never_past_now(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    later = datetime.now(UTC) - timedelta(minutes=5)
    async with AsyncSession(async_engine) as db:
        await advance_seen(db, user, later)
        await advance_seen(db, user, later - timedelta(hours=1))  # older: ignored
        await db.commit()
    async with AsyncSession(async_engine) as db:
        assert (await load_feed_preferences(db, user)).seen_at == later
        await advance_seen(db, user, datetime.now(UTC) + timedelta(days=1))
        await db.commit()
    async with AsyncSession(async_engine) as db:
        seen = (await load_feed_preferences(db, user)).seen_at
    assert seen is not None
    assert seen <= datetime.now(UTC)
