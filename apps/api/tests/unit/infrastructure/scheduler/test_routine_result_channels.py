"""A routine's answer takes the channels its owner switched on (ADR-406).

The answer is already in the chat: the push (Telegram, then the devices and ntfy)
leaves only with the push on, the open app hears it with the toast as switched, and
the banner's notice points at the answer the run archived.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.notifications.preferences import ChannelChoice
from src.domains.shared.notification_events import NotificationEvent
from src.infrastructure.proactive import notification_email
from src.infrastructure.proactive.channel_decisions import NotificationChannels
from src.infrastructure.scheduler import scheduled_action_notices as notices

pytestmark = pytest.mark.unit


class _Redis:
    def __init__(self) -> None:
        self.published: list[str] = []

    async def publish(self, channel: str, payload: str) -> None:
        self.published.append(payload)


async def _notify(
    choice: ChannelChoice, *, run_id: str | None = "run-1", answer: Any = None
) -> dict[str, Any]:
    redis = _Redis()
    # What left the app, in the order it left.
    left: list[str] = []
    fcm = MagicMock()
    fcm.send_to_user = AsyncMock(side_effect=lambda *_, **__: left.append("devices"))
    channels = AsyncMock(side_effect=lambda *_, **__: left.append("channels") or 1)
    mailbox = AsyncMock(side_effect=lambda *_, **__: left.append("email") or True)
    queued = AsyncMock(return_value=True)

    async def decide(user_id: Any, event: NotificationEvent) -> NotificationChannels:
        return NotificationChannels(event, choice)

    db = MagicMock()
    with (
        patch.object(notices, "decide_channels_now", decide),
        patch.object(notices, "send_notification_to_channels", channels),
        patch.object(notification_email, "deliver_notification_email", mailbox),
        patch.object(notices, "queue_notice", queued),
        patch.object(notices, "answer_of_run", AsyncMock(return_value=answer)),
        patch("src.domains.notifications.service.FCMNotificationService", return_value=fcm),
        patch("src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=redis)),
        patch.object(notices.settings, "channels_enabled", True),
    ):
        await notices.notify_result(
            db,
            user_id=uuid4(),
            action=SimpleNamespace(id=uuid4(), title="Weather"),
            content="<p>Sunny all day.</p>",
            user_language="en",
            discussion=uuid4(),
            run_id=run_id,
        )
    return {
        "redis": redis,
        "fcm": fcm,
        "channels": channels,
        "queued": queued,
        "mailbox": mailbox,
        "left": left,
    }


async def test_a_push_switched_off_leaves_nothing_outside_the_app() -> None:
    sent = await _notify(ChannelChoice(push=False, toast=True, banner=False))

    sent["channels"].assert_not_awaited()
    sent["fcm"].send_to_user.assert_not_awaited()
    assert len(sent["redis"].published) == 1


@pytest.mark.parametrize("toast", [True, False])
async def test_the_live_event_and_the_push_carry_the_same_toast_choice(toast: bool) -> None:
    sent = await _notify(ChannelChoice(push=True, toast=toast, banner=False))

    assert json.loads(sent["redis"].published[0])["toast"] is toast
    data = sent["fcm"].send_to_user.await_args.kwargs["data"]
    assert data["toast"] == ("true" if toast else "false")


async def test_the_banner_points_at_the_answer_the_run_archived() -> None:
    answer = SimpleNamespace(id=uuid4())

    sent = await _notify(ChannelChoice(push=False, toast=False, banner=True), answer=answer)

    assert sent["queued"].await_args.kwargs["message_id"] == answer.id
    assert sent["queued"].await_args.kwargs["event"] is NotificationEvent.ROUTINE


async def test_no_archived_answer_queues_nothing_and_never_fails() -> None:
    sent = await _notify(ChannelChoice(push=True, toast=True, banner=True), answer=None)

    sent["queued"].assert_not_awaited()


# --- the e-mail from LIA's own mailbox (spec 2026-12-23) ---------------------------------


async def test_an_answer_switched_to_email_leaves_from_lia_s_mailbox() -> None:
    sent = await _notify(ChannelChoice(push=False, toast=True, banner=False, email=True))

    (email,) = sent["mailbox"].await_args_list
    # The answer as the chat shows it, under the routine's own title, naming its run.
    assert email.kwargs["body"] == "<p>Sunny all day.</p>"
    assert email.kwargs["title"].endswith("Weather")
    assert (email.kwargs["run_id"], email.kwargs["language"]) == ("run-1", "en")
    # Switched on its own: the push stayed off.
    assert sent["left"] == ["email"]


async def test_an_answer_not_switched_to_email_asks_nothing_of_the_mailbox() -> None:
    sent = await _notify(ChannelChoice(push=True, toast=True, banner=True))

    sent["mailbox"].assert_not_awaited()


async def test_the_email_leaves_before_the_push_writes_its_device_rows() -> None:
    sent = await _notify(ChannelChoice(push=True, toast=True, banner=False, email=True))

    # The push reads and writes its device rows on the tick's session: every network call
    # that is not the push goes before it, so no row lock is held across one (ADR-304).
    assert sent["left"] == ["email", "channels", "devices"]
