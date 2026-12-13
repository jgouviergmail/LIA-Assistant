"""The banner's notices on real PostgreSQL (ADR-406).

What only the database proves: a notice is a POINTER that dies with its record (the
cascade fires, the one-target CHECK never sees a half row — ADR-276); a replayed
delivery adds nothing; the page and its total come from ONE statement, newest first;
« mark all as read » spares what arrived after the page was read; another account's
notice is never touched; and the tabs are told only once the write is committed.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.conversation_target import ConversationKind
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.notifications import notice_signal
from src.domains.notifications.models import NotificationNotice
from src.domains.notifications.notice_reader import read_notices
from src.domains.notifications.notices import dismiss_notice, dismiss_notices, post_notice
from src.domains.shared.notification_events import NotificationEvent
from src.domains.sms.models import SmsMessage
from src.domains.users.models import User

pytestmark = pytest.mark.integration


async def _account(db: AsyncSession) -> tuple[User, Conversation]:
    user = User(
        email=f"notices-{uuid.uuid4().hex[:10]}@example.com", hashed_password="x", is_active=True
    )
    db.add(user)
    await db.flush()
    conversation = Conversation(
        id=uuid.uuid4(),
        user_id=user.id,
        title="Main",
        message_count=0,
        total_tokens=0,
        kind=ConversationKind.MAIN,
    )
    db.add(conversation)
    await db.flush()
    return user, conversation


async def _message(
    db: AsyncSession,
    conversation: Conversation,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> ConversationMessage:
    message = ConversationMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=content,
        message_metadata=metadata or {"type": "proactive_heartbeat"},
    )
    db.add(message)
    await db.flush()
    return message


async def _sms(db: AsyncSession, user: User) -> SmsMessage:
    sms = SmsMessage(
        user_id=user.id,
        direction="out",
        sender_encrypted="x",
        sender_hash="h" * 64,
        body_encrypted="x",
        origin="test",
        received_at=datetime.now(UTC),
        date_kind="exact",
        logical_bytes=1,
    )
    db.add(sms)
    await db.flush()
    return sms


async def _age(db: AsyncSession, notice_id: uuid.UUID, minutes: int) -> None:
    """Move a notice into the past: the order is the order notices arrived in."""
    await db.execute(
        update(NotificationNotice)
        .where(NotificationNotice.id == notice_id)
        .values(created_at=datetime.now(UTC) - timedelta(minutes=minutes))
    )


async def _notice_id(db: AsyncSession, message_id: uuid.UUID) -> uuid.UUID:
    return (
        await db.execute(
            select(NotificationNotice.id).where(NotificationNotice.message_id == message_id)
        )
    ).scalar_one()


async def _drain() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


@pytest.fixture
def published() -> Any:
    with patch.object(notice_signal, "publish_to_user", AsyncMock(return_value=True)) as mock:
        yield mock


async def test_a_notice_reads_as_its_message_and_dies_with_it(
    async_session: AsyncSession, published: AsyncMock
) -> None:
    user, conversation = await _account(async_session)
    message = await _message(
        async_session, conversation, '<div class="lia-response"><p>Le <b>train</b> part.</p></div>'
    )

    assert await post_notice(
        async_session, user_id=user.id, event=NotificationEvent.HEARTBEAT, message_id=message.id
    )
    page = await read_notices(async_session, user.id, limit=20)

    assert page.total == 1
    (item,) = page.items
    assert item.event is NotificationEvent.HEARTBEAT
    assert item.preview == "Le train part."
    assert item.preview_truncated is False and item.sensitive is False
    assert item.target.kind == "chat"
    assert item.target.message_id == message.id
    assert item.target.conversation_id == conversation.id
    assert item.target.main is True

    # The record goes (a reset deletes its rows): the pointer goes with it, no CHECK trips.
    await async_session.execute(
        delete(ConversationMessage).where(ConversationMessage.id == message.id)
    )
    assert (await read_notices(async_session, user.id, limit=20)).total == 0


async def test_an_sms_notice_names_its_sms_and_dies_with_it(async_session: AsyncSession) -> None:
    user, _ = await _account(async_session)
    sms = await _sms(async_session, user)

    assert await post_notice(
        async_session, user_id=user.id, event=NotificationEvent.SMS, sms_message_id=sms.id
    )
    (item,) = (await read_notices(async_session, user.id, limit=20)).items
    assert item.target.kind == "sms" and item.target.message_id == sms.id
    # The web reads an SMS through its own route (authority, sender's name): never here.
    assert item.preview is None

    await async_session.execute(delete(SmsMessage).where(SmsMessage.id == sms.id))
    assert (await read_notices(async_session, user.id, limit=20)).total == 0


async def test_a_replayed_delivery_adds_nothing(async_session: AsyncSession) -> None:
    user, conversation = await _account(async_session)
    message = await _message(async_session, conversation, "Rappel")

    first = await post_notice(
        async_session, user_id=user.id, event=NotificationEvent.REMINDER, message_id=message.id
    )
    second = await post_notice(
        async_session, user_id=user.id, event=NotificationEvent.REMINDER, message_id=message.id
    )

    assert (first, second) == (True, False)
    assert (await read_notices(async_session, user.id, limit=20)).total == 1


async def test_the_page_is_newest_first_with_the_exact_total(async_session: AsyncSession) -> None:
    user, conversation = await _account(async_session)
    messages = [await _message(async_session, conversation, f"N{index}") for index in range(3)]
    for age, message in zip((30, 20, 10), messages, strict=True):
        await post_notice(
            async_session, user_id=user.id, event=NotificationEvent.INTEREST, message_id=message.id
        )
        await _age(async_session, await _notice_id(async_session, message.id), age)

    page = await read_notices(async_session, user.id, limit=2)

    assert page.total == 3
    assert [item.preview for item in page.items] == ["N2", "N1"]


async def test_a_long_or_private_message_says_so(async_session: AsyncSession) -> None:
    user, conversation = await _account(async_session)
    long_message = await _message(async_session, conversation, "x " * 3000)
    private = await _message(
        async_session,
        conversation,
        "Votre rendez-vous médical",
        {"type": "proactive_discussion", "sensitive_in_app_only": True},
    )
    reminder = await _message(
        async_session,
        conversation,
        "🔔 Appeler",
        {
            "type": "reminder_notification",
            "firing_id": str(uuid.uuid4()),
            "snoozable_until": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        },
    )
    for event, message in (
        (NotificationEvent.HEARTBEAT, long_message),
        (NotificationEvent.DISCUSSION, private),
        (NotificationEvent.REMINDER, reminder),
    ):
        await post_notice(async_session, user_id=user.id, event=event, message_id=message.id)

    items = {
        item.event: item for item in (await read_notices(async_session, user.id, limit=20)).items
    }

    assert items[NotificationEvent.HEARTBEAT].preview_truncated is True
    assert items[NotificationEvent.DISCUSSION].sensitive is True
    snooze = items[NotificationEvent.REMINDER].snooze
    assert snooze is not None and snooze.until > datetime.now(UTC)
    # The banner offers the toast's « later »: the instance's short delay rides along.
    assert snooze.short_minutes == settings.reminder_snooze_short_minutes
    assert items[NotificationEvent.HEARTBEAT].snooze is None


async def test_mark_all_as_read_spares_what_arrived_after_the_page(
    async_session: AsyncSession,
) -> None:
    user, conversation = await _account(async_session)
    seen = [await _message(async_session, conversation, f"S{index}") for index in range(2)]
    for message in seen:
        await post_notice(
            async_session, user_id=user.id, event=NotificationEvent.ROUTINE, message_id=message.id
        )
        await _age(async_session, await _notice_id(async_session, message.id), 5)
    page = await read_notices(async_session, user.id, limit=20)
    later = await _message(async_session, conversation, "Later")
    await post_notice(
        async_session, user_id=user.id, event=NotificationEvent.ROUTINE, message_id=later.id
    )

    dismissed = await dismiss_notices(async_session, user_id=user.id, up_to=page.as_of)

    assert dismissed == 2
    assert [
        item.preview for item in (await read_notices(async_session, user.id, limit=20)).items
    ] == ["Later"]


async def test_another_accounts_notice_is_never_touched(async_session: AsyncSession) -> None:
    owner, conversation = await _account(async_session)
    stranger, _ = await _account(async_session)
    message = await _message(async_session, conversation, "Mine")
    await post_notice(
        async_session, user_id=owner.id, event=NotificationEvent.WORKBOARD, message_id=message.id
    )
    notice_id = await _notice_id(async_session, message.id)

    assert await dismiss_notice(async_session, user_id=stranger.id, notice_id=notice_id) is False
    assert await dismiss_notices(async_session, user_id=stranger.id, up_to=datetime.now(UTC)) == 0
    assert (await read_notices(async_session, owner.id, limit=20)).total == 1
    assert await dismiss_notice(async_session, user_id=owner.id, notice_id=notice_id) is True
    assert await dismiss_notice(async_session, user_id=owner.id, notice_id=notice_id) is False


async def test_the_oldest_leave_past_the_ceiling(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "notification_notices_max_per_user", 2)
    user, conversation = await _account(async_session)
    messages = [await _message(async_session, conversation, f"C{index}") for index in range(3)]
    for age, message in zip((30, 20), messages[:2], strict=True):
        await post_notice(
            async_session, user_id=user.id, event=NotificationEvent.PEERS, message_id=message.id
        )
        await _age(async_session, await _notice_id(async_session, message.id), age)

    await post_notice(
        async_session, user_id=user.id, event=NotificationEvent.PEERS, message_id=messages[2].id
    )

    page = await read_notices(async_session, user.id, limit=20)
    assert [item.preview for item in page.items] == ["C2", "C1"]


async def test_the_tabs_are_told_after_the_commit_only(
    async_session: AsyncSession, published: AsyncMock
) -> None:
    user, conversation = await _account(async_session)
    await async_session.commit()
    message = await _message(async_session, conversation, "Signal")

    await post_notice(
        async_session, user_id=user.id, event=NotificationEvent.MEETING, message_id=message.id
    )
    await _drain()
    published.assert_not_awaited()

    await async_session.commit()
    await _drain()
    published.assert_awaited_once_with(user.id, {"type": "notices_changed"})

    published.reset_mock()
    notice_id = await _notice_id(async_session, message.id)
    await dismiss_notice(async_session, user_id=user.id, notice_id=notice_id)
    await async_session.rollback()
    await _drain()
    published.assert_not_awaited()  # rolled back: nothing changed, nothing said
