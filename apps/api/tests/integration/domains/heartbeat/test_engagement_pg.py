"""A reply under a notification, against a real server.

Three things only PostgreSQL answers, each a defect a statement-shape test
cannot see:

- **the mark is written once, by its owner.** A conditional ``UPDATE``: a later
  message must not move the instant, and an id from another account must touch
  nothing.
- **« reacted » is a thumb or a reply INSIDE the window.** The window is an
  interval the server compares, on rows that carry one signal, both, or neither.
- **the row a message follows is the newest one the person could SEE.** A run's
  hidden rows are archived in the same discussion and are not what they answer.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.constants import HEARTBEAT_REPLY_WINDOW_MINUTES
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.conversations.reply_target import latest_visible_message
from src.domains.heartbeat import engagement
from src.domains.heartbeat.engagement import reaction_of
from src.domains.heartbeat.feedback_summary import read_proactive_feedback
from src.domains.heartbeat.models import HeartbeatNotification
from src.domains.heartbeat.repository import HeartbeatNotificationRepository
from src.domains.users.models import User

pytestmark = pytest.mark.integration

SENT = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
INSIDE = timedelta(minutes=HEARTBEAT_REPLY_WINDOW_MINUTES - 1)
OUTSIDE = timedelta(minutes=HEARTBEAT_REPLY_WINDOW_MINUTES + 1)


@pytest_asyncio.fixture
async def committed(async_engine: Any, test_database_url: str) -> Any:
    """A sessionmaker whose writes really commit, and the account they hang off.

    Depends on ``async_engine`` so the schema exists. Every row under test hangs
    off the account by CASCADE, so deleting it at the end removes them all.
    """
    engine = create_async_engine(test_database_url, echo=False)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    marker = f"heartbeat_engagement_{uuid4().hex}@test.local"
    yield maker, marker
    async with maker() as session:
        await session.execute(delete(User).where(User.email.like(f"%{marker}")))
        await session.commit()
    await engine.dispose()


async def _account(maker: Any, marker: str, *, name: str = "owner") -> UUID:
    async with maker() as session:
        user = User(email=f"{name}.{marker}", hashed_password="x", is_active=True, is_verified=True)
        session.add(user)
        await session.commit()
        return UUID(str(user.id))


async def _notification(
    maker: Any,
    user_id: UUID,
    *,
    sent_at: datetime = SENT,
    thumb: str | None = None,
    replied_after: timedelta | None = None,
) -> UUID:
    async with maker() as session:
        row = HeartbeatNotification(
            user_id=user_id,
            run_id=f"proactive_heartbeat_{uuid4().hex}",
            content="A notification.",
            content_hash="0" * 64,
            sources_used="[]",
            created_at=sent_at,
            user_feedback=thumb,
            replied_at=None if replied_after is None else sent_at + replied_after,
        )
        session.add(row)
        await session.commit()
        return UUID(str(row.id))


async def _replied_at(maker: Any, notification_id: UUID) -> datetime | None:
    async with maker() as session:
        row = await session.get(HeartbeatNotification, notification_id)
        assert row is not None
        return row.replied_at


async def _discussion(maker: Any, user_id: UUID) -> UUID:
    async with maker() as session:
        conversation = Conversation(user_id=user_id)
        session.add(conversation)
        await session.commit()
        return UUID(str(conversation.id))


async def _said(
    maker: Any,
    conversation_id: UUID,
    *,
    at: datetime,
    role: str = "assistant",
    metadata: dict[str, Any] | None = None,
    hidden: bool = False,
) -> None:
    async with maker() as session:
        session.add(
            ConversationMessage(
                conversation_id=conversation_id,
                role=role,
                content="words",
                message_metadata=metadata,
                hidden=hidden,
                created_at=at,
            )
        )
        await session.commit()


def _archived(notification_id: UUID) -> dict[str, Any]:
    """The metadata the dispatcher archives a heartbeat notification with."""
    return {"type": "proactive_heartbeat", "target_id": str(notification_id)}


class TestTheMark:
    async def test_it_is_written_once_and_never_moved(self, committed: Any) -> None:
        maker, marker = committed
        user_id = await _account(maker, marker)
        notification_id = await _notification(maker, user_id)
        first, later = SENT + timedelta(minutes=4), SENT + timedelta(hours=5)

        async with maker() as session:
            repository = HeartbeatNotificationRepository(session)
            assert await repository.mark_replied(notification_id, user_id, first) is True
            assert await repository.mark_replied(notification_id, user_id, later) is False
            await session.commit()

        assert await _replied_at(maker, notification_id) == first

    async def test_another_accounts_id_touches_nothing(self, committed: Any) -> None:
        maker, marker = committed
        owner = await _account(maker, marker)
        stranger = await _account(maker, marker, name="stranger")
        notification_id = await _notification(maker, owner)

        async with maker() as session:
            marked = await HeartbeatNotificationRepository(session).mark_replied(
                notification_id, stranger, SENT + timedelta(minutes=1)
            )
            await session.commit()

        assert marked is False
        assert await _replied_at(maker, notification_id) is None


class TestWhatCountsAsAReaction:
    async def test_a_thumb_or_a_reply_inside_the_window_and_nothing_else(
        self, committed: Any
    ) -> None:
        maker, marker = committed
        user_id = await _account(maker, marker)
        await _notification(maker, user_id, thumb="thumbs_down")
        await _notification(maker, user_id, replied_after=INSIDE)
        await _notification(maker, user_id, thumb="thumbs_up", replied_after=INSIDE)
        # Written under it hours later: the person came back, not answered.
        await _notification(maker, user_id, replied_after=OUTSIDE)
        await _notification(maker, user_id)

        async with maker() as session:
            feedback = await read_proactive_feedback(session, user_id, SENT - timedelta(days=1))
            rows = (
                (
                    await session.execute(
                        select(HeartbeatNotification).where(
                            HeartbeatNotification.user_id == user_id
                        )
                    )
                )
                .scalars()
                .all()
            )

        assert (feedback.sent, feedback.reacted) == (5, 3)
        # One fact, two readers: the server counts it for the proposal, Python
        # labels it for the decision. They must name the same notifications.
        labelled = [reaction_of(row.user_feedback, row.replied_at, row.created_at) for row in rows]
        assert sum(label is not None for label in labelled) == feedback.reacted
        assert sorted(label for label in labelled if label) == ["answered", "disliked", "liked"]

    async def test_only_the_window_asked_for_is_counted(self, committed: Any) -> None:
        maker, marker = committed
        user_id = await _account(maker, marker)
        await _notification(maker, user_id, sent_at=SENT - timedelta(days=40), thumb="thumbs_up")
        await _notification(maker, user_id)

        async with maker() as session:
            feedback = await read_proactive_feedback(session, user_id, SENT - timedelta(days=1))

        assert (feedback.sent, feedback.reacted) == (1, 0)


class TestWhatAMessageFollows:
    async def test_the_newest_row_the_person_could_see(self, committed: Any) -> None:
        maker, marker = committed
        user_id = await _account(maker, marker)
        conversation_id = await _discussion(maker, user_id)
        notification_id = uuid4()
        await _said(maker, conversation_id, at=SENT - timedelta(hours=1))
        await _said(maker, conversation_id, at=SENT, metadata=_archived(notification_id))
        # A ticket LIA ran alone, archived hidden in the same discussion.
        await _said(maker, conversation_id, at=SENT + timedelta(minutes=5), hidden=True)

        async with maker() as session:
            last = await latest_visible_message(session, conversation_id)

        assert last is not None
        assert (last.message_type, last.target_id) == ("proactive_heartbeat", str(notification_id))

    async def test_an_empty_discussion_follows_nothing(self, committed: Any) -> None:
        maker, marker = committed
        conversation_id = await _discussion(maker, await _account(maker, marker))

        async with maker() as session:
            assert await latest_visible_message(session, conversation_id) is None


class TestFromTheDiscussionToTheRow:
    """``note_reply`` whole: the discussion read, the id parsed, the row marked."""

    @pytest.fixture
    def on_the_test_database(self, committed: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
        maker, _ = committed

        @asynccontextmanager
        async def _db() -> AsyncIterator[AsyncSession]:
            async with maker() as session:
                yield session
                await session.commit()

        monkeypatch.setattr("src.infrastructure.database.get_db_context", _db)
        return committed

    async def test_a_notification_standing_last_is_marked(self, on_the_test_database: Any) -> None:
        maker, marker = on_the_test_database
        user_id = await _account(maker, marker)
        conversation_id = await _discussion(maker, user_id)
        notification_id = await _notification(maker, user_id)
        await _said(maker, conversation_id, at=SENT, metadata=_archived(notification_id))
        # The notification left: the reply window opens, on the test Redis.
        await engagement.note_replyable(user_id)

        assert await engagement.note_reply(conversation_id, user_id) is True
        assert await _replied_at(maker, notification_id) is not None

    async def test_outside_every_reply_window_nothing_is_marked(
        self, on_the_test_database: Any
    ) -> None:
        """No notification left within the window: the discussion is not even read."""
        maker, marker = on_the_test_database
        user_id = await _account(maker, marker)
        conversation_id = await _discussion(maker, user_id)
        notification_id = await _notification(maker, user_id)
        await _said(maker, conversation_id, at=SENT, metadata=_archived(notification_id))

        assert await engagement.note_reply(conversation_id, user_id) is False
        assert await _replied_at(maker, notification_id) is None

    async def test_a_notification_something_was_said_after_is_not(
        self, on_the_test_database: Any
    ) -> None:
        maker, marker = on_the_test_database
        user_id = await _account(maker, marker)
        conversation_id = await _discussion(maker, user_id)
        notification_id = await _notification(maker, user_id)
        await _said(maker, conversation_id, at=SENT, metadata=_archived(notification_id))
        await _said(maker, conversation_id, at=SENT + timedelta(minutes=30))
        await engagement.note_replyable(user_id)

        assert await engagement.note_reply(conversation_id, user_id) is False
        assert await _replied_at(maker, notification_id) is None
