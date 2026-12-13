"""A message written right under a notification is a reaction to it.

A thumb was the only reaction the heartbeat could see, and nobody gives one:
0 thumbs on the last 100 notifications of the development instance (measured
2026-12-08). Three notifications in four end with a question, and the answer is
typed in the chat — a reaction the code read as silence, so the « review your
notifications » proposal opened for anyone at twenty notifications without a
thumb. When the person's own message directly follows a heartbeat notification,
that notification is marked answered.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.constants import HEARTBEAT_REPLY_WINDOW_MINUTES
from src.core.field_names import FIELD_TARGET_ID
from src.domains.conversations.reply_target import ReplyTarget
from src.domains.heartbeat import engagement
from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask, _as_uuid
from src.infrastructure.proactive.notification import NotificationDispatcher

pytestmark = pytest.mark.unit

USER = uuid4()
CONVERSATION = uuid4()
NOTIFICATION = uuid4()
NOW = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


def _last(message_type: str | None, target_id: str | None = str(NOTIFICATION)) -> ReplyTarget:
    return ReplyTarget(message_type=message_type, target_id=target_id, created_at=NOW)


def _cache(*, window_open: bool | Exception = True) -> MagicMock:
    """Redis as the reply window reads it: open, closed, or unreadable."""
    redis = MagicMock()
    redis.exists = AsyncMock(
        side_effect=window_open if isinstance(window_open, Exception) else None,
        return_value=None if isinstance(window_open, Exception) else int(window_open),
    )
    redis.set = AsyncMock()
    return redis


async def _note(
    last: ReplyTarget | None | Exception, *, window_open: bool | Exception = True
) -> tuple[bool, AsyncMock]:
    """Run the real ``note_reply`` over a stand-in cache, session and repository."""
    repository = MagicMock()
    repository.mark_replied = AsyncMock(return_value=True)
    lookup = AsyncMock(return_value=last)
    if isinstance(last, Exception):
        lookup.side_effect = last

    @asynccontextmanager
    async def _db() -> AsyncIterator[MagicMock]:
        yield MagicMock()

    with (
        patch(
            "src.infrastructure.cache.redis.get_redis_cache",
            AsyncMock(return_value=_cache(window_open=window_open)),
        ),
        patch("src.infrastructure.database.get_db_context", _db),
        patch.object(engagement, "latest_visible_message", lookup),
        patch.object(engagement, "HeartbeatNotificationRepository", return_value=repository),
    ):
        noted = await engagement.note_reply(CONVERSATION, USER)
    mark = repository.mark_replied
    mark.looked = lookup.await_count
    return noted, mark


async def test_a_message_right_under_a_heartbeat_notification_marks_it_answered() -> None:
    noted, mark = await _note(_last("proactive_heartbeat"))

    assert noted is True
    mark.assert_awaited_once()
    assert mark.await_args.args[:2] == (NOTIFICATION, USER)


@pytest.mark.parametrize(
    "last",
    [
        None,
        _last("proactive_interest"),
        _last("proactive_reminder"),
        _last(None, None),
    ],
    ids=["empty discussion", "an interest", "a reminder", "an ordinary answer"],
)
async def test_a_message_under_anything_else_marks_nothing(last: ReplyTarget | None) -> None:
    noted, mark = await _note(last)

    assert noted is False
    mark.assert_not_awaited()


@pytest.mark.parametrize("unreadable", [None, "", "heartbeat_3fa9c1"])
async def test_a_notification_that_names_no_row_marks_nothing(unreadable: str | None) -> None:
    """Cards archived before the row id travelled with them point at nothing."""
    noted, mark = await _note(_last("proactive_heartbeat", unreadable))

    assert noted is False
    mark.assert_not_awaited()


def test_the_card_the_dispatcher_archives_is_the_card_a_reply_is_read_from() -> None:
    """The card's writer and its reader, held together.

    The dispatcher archives a notification under its task's type and the id its
    audit row is then created with; a reply is recognised from those two values.
    Either side respelled alone turns every answer into a silence, which is the
    defect the mark exists to end.
    """
    target_id = str(uuid4())
    archived = NotificationDispatcher._full_metadata(
        HeartbeatProactiveTask.task_type, target_id, {}, None
    )

    assert archived["type"] == engagement._HEARTBEAT_MESSAGE_TYPE
    assert engagement._notification_id(archived[FIELD_TARGET_ID]) == _as_uuid(target_id)


async def test_a_failure_never_reaches_the_persons_turn() -> None:
    """The mark is a measurement; the turn it rides on is somebody waiting."""
    noted, mark = await _note(RuntimeError("database gone"))

    assert noted is False
    mark.assert_not_awaited()


class TestTheReplyWindow:
    """The database is asked only while a heartbeat notification can still be answered.

    Every message of every person used to cost a read of their discussion, for a
    mark that only matters within ``HEARTBEAT_REPLY_WINDOW_MINUTES`` of a
    notification — the window both readers of the mark apply.
    """

    async def test_with_no_notification_left_recently_nothing_is_read(self) -> None:
        noted, mark = await _note(_last("proactive_heartbeat"), window_open=False)

        assert noted is False
        assert mark.looked == 0
        mark.assert_not_awaited()

    async def test_an_unreadable_cache_leaves_the_database_to_decide(self) -> None:
        noted, mark = await _note(_last("proactive_heartbeat"), window_open=RuntimeError("down"))

        assert noted is True
        mark.assert_awaited_once()

    async def test_a_notification_that_leaves_opens_the_window(self) -> None:
        redis = _cache()

        with patch("src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=redis)):
            await engagement.note_replyable(USER)

        assert redis.set.await_args.args[0] == f"heartbeat:replyable:{USER}"
        assert redis.set.await_args.kwargs["ex"] == HEARTBEAT_REPLY_WINDOW_MINUTES * 60

    async def test_a_cache_that_cannot_open_it_never_fails_the_send(self) -> None:
        with patch(
            "src.infrastructure.cache.redis.get_redis_cache",
            AsyncMock(side_effect=RuntimeError("down")),
        ):
            await engagement.note_replyable(USER)

    async def test_the_heartbeat_opens_it_when_its_notification_has_left(self) -> None:
        from src.domains.heartbeat import proactive_task
        from src.domains.heartbeat.schemas import (
            HeartbeatContext,
            HeartbeatDecision,
            HeartbeatTarget,
        )
        from src.infrastructure.proactive.base import ContentSource, ProactiveTaskResult

        target = HeartbeatTarget(
            context=HeartbeatContext(),
            decision=HeartbeatDecision(action="notify", reason="-", message_draft="A draft."),
        )
        result = ProactiveTaskResult(
            success=True, content="A draft.", source=ContentSource.HEARTBEAT, target_id=str(uuid4())
        )

        @asynccontextmanager
        async def _db() -> AsyncIterator[MagicMock]:
            session = MagicMock()
            session.commit = AsyncMock()
            yield session

        with (
            patch.object(proactive_task, "get_db_context", _db),
            patch.object(proactive_task, "settle_sms_notification", AsyncMock()),
            patch.object(proactive_task, "store_heartbeat_continuity", AsyncMock()),
            patch("src.domains.heartbeat.repository.HeartbeatNotificationRepository") as repository,
            patch.object(proactive_task, "note_departure_told", AsyncMock()),
            patch.object(proactive_task, "note_replyable", AsyncMock()) as opened,
        ):
            repository.return_value.create = AsyncMock()
            await proactive_task.HeartbeatProactiveTask().on_notification_sent(USER, target, result)

        opened.assert_awaited_once_with(USER)
