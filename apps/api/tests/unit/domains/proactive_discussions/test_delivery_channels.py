"""A proactive opening takes the channels its owner switched on (ADR-406).

The opening is already in the chat when it is delivered: the delivery says it live
(the toast flag the person chose), and pushes it — devices, ntfy, Telegram — only
when the push is switched on.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.domains.notifications.preferences import ChannelChoice
from src.domains.proactive_discussions.outbox_repository import DiscussionDelivery
from src.domains.shared.notification_events import NotificationEvent
from src.infrastructure.proactive import discussion_delivery
from src.infrastructure.proactive.channel_decisions import NotificationChannels

pytestmark = pytest.mark.unit


def _envelope(owner: Any) -> DiscussionDelivery:
    return DiscussionDelivery(
        owner_id=owner,
        opening_id=uuid4(),
        attempt=uuid4(),
        conversation_id=uuid4(),
        message_id=uuid4(),
        run_id=uuid4(),
        context_epoch=0,
        language="en",
        text="Shall we talk about your trip?",
        sensitive=False,
        metadata={},
    )


@pytest.fixture
def delivery(monkeypatch: pytest.MonkeyPatch) -> dict[str, AsyncMock]:
    owner = uuid4()
    envelope = _envelope(owner)
    repository = MagicMock()
    repository.claim_delivery = AsyncMock(return_value=envelope)
    repository.settle_delivery = AsyncMock()

    @asynccontextmanager
    async def context() -> AsyncIterator[MagicMock]:
        yield MagicMock()

    published = AsyncMock(return_value=True)
    outside = AsyncMock(return_value=True)
    monkeypatch.setattr(discussion_delivery, "get_db_context", context)
    monkeypatch.setattr(
        discussion_delivery, "DiscussionOutboxRepository", MagicMock(return_value=repository)
    )
    monkeypatch.setattr(discussion_delivery, "_may_send", AsyncMock(return_value=True))
    monkeypatch.setattr(discussion_delivery, "publish_to_user", published)
    monkeypatch.setattr(discussion_delivery, "_send_outside", outside)
    return {"owner": owner, "published": published, "outside": outside, "envelope": envelope}


def _choose(monkeypatch: pytest.MonkeyPatch, choice: ChannelChoice) -> None:
    async def decide(user_id: Any, event: NotificationEvent) -> NotificationChannels:
        return NotificationChannels(event, choice)

    monkeypatch.setattr(discussion_delivery, "decide_channels_now", decide)


async def test_a_push_switched_off_keeps_the_opening_in_the_app(
    delivery: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _choose(monkeypatch, ChannelChoice(push=False, toast=True, banner=True))

    accepted = await discussion_delivery.dispatch_discussion(delivery["owner"], uuid4())

    assert accepted is True  # the open app heard it
    delivery["outside"].assert_not_awaited()


@pytest.mark.parametrize("toast", [True, False])
async def test_the_live_event_and_the_push_carry_the_same_toast_choice(
    delivery: dict[str, Any], monkeypatch: pytest.MonkeyPatch, toast: bool
) -> None:
    _choose(monkeypatch, ChannelChoice(push=True, toast=toast, banner=False))

    await discussion_delivery.dispatch_discussion(delivery["owner"], uuid4())

    payload = delivery["published"].await_args.args[1]
    assert payload["toast"] is toast
    assert delivery["outside"].await_args.kwargs == {"toast": toast}
