"""Per-event channel preferences on real PostgreSQL (ADR-406).

What a double cannot prove: one switch is ONE atomic statement, so two switches
flipped at the same instant — two tabs, a phone and a computer — both survive
(a read-then-write in Python would lose one); the policy door reads what was
written, and the instance's banner switch outranks the person's.
"""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.core.config import settings
from src.domains.notifications.channel_policy import channels_for
from src.domains.notifications.preference_repository import NotificationPreferenceRepository
from src.domains.notifications.preferences import ChannelChoice
from src.domains.shared.notification_events import NotificationChannel, NotificationEvent
from src.domains.users.models import User

pytestmark = pytest.mark.integration

ALL_ON = ChannelChoice(push=True, toast=True, banner=True)


async def _user(db: AsyncSession) -> User:
    user = User(
        email=f"channels-{uuid4().hex[:10]}@example.com",
        hashed_password="x",
        is_active=True,
        full_name="Channels Proof",
    )
    db.add(user)
    await db.flush()
    return user


async def test_switches_flipped_at_the_same_instant_all_survive(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    sessions = async_sessionmaker(async_engine, expire_on_commit=False)
    async with sessions() as db:
        owner = await _user(db)
        await db.commit()
    committed_user_ids.append(owner.id)
    flips = [
        (NotificationEvent.INTEREST, NotificationChannel.PUSH),
        (NotificationEvent.INTEREST, NotificationChannel.TOAST),
        (NotificationEvent.SMS, NotificationChannel.BANNER),
        (NotificationEvent.HEARTBEAT, NotificationChannel.PUSH),
    ]

    async def flip(event: NotificationEvent, channel: NotificationChannel) -> None:
        async with sessions() as db:
            await NotificationPreferenceRepository(db).set_channel(owner.id, event, channel, False)
            await db.commit()

    await asyncio.gather(*(flip(event, channel) for event, channel in flips))

    async with sessions() as db:
        stored = await NotificationPreferenceRepository(db).overrides_for(owner.id)
    assert stored == {
        "interest": {"push": False, "toast": False},
        "sms": {"banner": False},
        "heartbeat": {"push": False},
    }


async def test_a_switch_turned_back_on_reads_on(async_session: AsyncSession) -> None:
    owner = await _user(async_session)
    repository = NotificationPreferenceRepository(async_session)

    await repository.set_channel(
        owner.id, NotificationEvent.REMINDER, NotificationChannel.TOAST, False
    )
    stored = await repository.set_channel(
        owner.id, NotificationEvent.REMINDER, NotificationChannel.TOAST, True
    )

    assert stored == {"reminder": {"toast": True}}
    assert await channels_for(async_session, owner.id, NotificationEvent.REMINDER) == ALL_ON


async def test_the_door_reads_the_person_and_the_instance(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _user(async_session)
    await NotificationPreferenceRepository(async_session).set_channel(
        owner.id, NotificationEvent.INTEREST, NotificationChannel.PUSH, False
    )

    assert await channels_for(async_session, owner.id, NotificationEvent.INTEREST) == ChannelChoice(
        push=False, toast=True, banner=True
    )
    # Nothing stored for another account: every channel on (Q1).
    assert await channels_for(async_session, uuid4(), NotificationEvent.INTEREST) == ALL_ON
    # Outside the grid: said live and pushed as its caller decides, never queued.
    assert await channels_for(async_session, owner.id, None) == ChannelChoice(
        push=True, toast=True, banner=False
    )

    monkeypatch.setattr(settings, "notification_banner_enabled", False)
    assert await channels_for(async_session, owner.id, NotificationEvent.REMINDER) == ChannelChoice(
        push=True, toast=True, banner=False
    )
