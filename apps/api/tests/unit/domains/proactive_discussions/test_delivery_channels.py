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
    return {
        "owner": owner,
        "published": published,
        "outside": outside,
        "envelope": envelope,
        "repository": repository,
    }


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


# --- the e-mail from LIA's own mailbox (spec 2026-12-23) ---------------------------------

_BY_EMAIL = ChannelChoice(push=False, toast=True, banner=True, email=True)


@pytest.fixture
def mailbox(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """LIA's own mailbox, as the chain asks it: it answers that the e-mail left."""
    door = AsyncMock(return_value=True)
    monkeypatch.setattr(discussion_delivery, "deliver_notification_email", door)
    return door


async def test_an_opening_switched_to_email_leaves_by_email_under_its_first_words(
    delivery: dict[str, Any], mailbox: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _choose(monkeypatch, _BY_EMAIL)
    envelope = delivery["envelope"]

    await discussion_delivery.dispatch_discussion(delivery["owner"], uuid4())

    # The opening has no title of its own: its first words are the subject.
    mailbox.assert_awaited_once_with(
        delivery["owner"],
        title="Shall we talk about your trip?",
        body=envelope.text,
        run_id=str(envelope.run_id),
        language="en",
    )
    # Switched on its own: the push stayed off.
    delivery["outside"].assert_not_awaited()


async def test_an_opening_not_switched_to_email_asks_nothing_of_the_mailbox(
    delivery: dict[str, Any], mailbox: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _choose(monkeypatch, ChannelChoice(push=True, toast=True, banner=True))

    await discussion_delivery.dispatch_discussion(delivery["owner"], uuid4())

    mailbox.assert_not_awaited()


async def test_a_private_opening_never_leaves_the_app_by_email(
    delivery: dict[str, Any], mailbox: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _choose(monkeypatch, _BY_EMAIL)
    private = delivery["envelope"].model_copy(update={"sensitive": True})
    delivery["repository"].claim_delivery.return_value = private

    await discussion_delivery.dispatch_discussion(delivery["owner"], uuid4())

    mailbox.assert_not_awaited()


async def test_an_opening_that_may_no_longer_go_out_is_not_emailed(
    delivery: dict[str, Any], mailbox: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _choose(monkeypatch, _BY_EMAIL)
    # Allowed when the delivery starts, withdrawn before the e-mail would leave.
    monkeypatch.setattr(discussion_delivery, "_may_send", AsyncMock(side_effect=[True, False]))

    await discussion_delivery.dispatch_discussion(delivery["owner"], uuid4())

    mailbox.assert_not_awaited()


async def test_an_email_that_left_is_a_transport_that_accepted_the_opening(
    delivery: dict[str, Any], mailbox: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _choose(monkeypatch, _BY_EMAIL)
    delivery["published"].return_value = False

    assert await discussion_delivery.dispatch_discussion(delivery["owner"], uuid4()) is True
