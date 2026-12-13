"""The dispatcher obeys the person's per-event channels (ADR-406).

Every test runs the REAL ``dispatch`` over scripted channels: a push switched off
leaves no device, no ntfy topic and no Telegram message, while the archive and the
live event stay (a switch removes a channel, never the record); the banner keeps an
archived notification only when switched on; the toast flag the live event and the
push carry is the person's one choice; the caller's own veto still wins.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.notifications.preferences import ChannelChoice
from src.domains.shared.notification_events import (
    NotificationEvent,
    UndeclaredNotificationTaskTypeError,
)
from src.infrastructure.proactive.notification import NotificationResult
from tests.helpers.notifications import ScriptedChannels, ScriptedDispatcher

pytestmark = pytest.mark.unit


async def _dispatch(
    channels: ScriptedChannels, *, task_type: str = "interest", push_enabled: bool = True
) -> NotificationResult:
    db = AsyncMock(spec=AsyncSession)
    return await ScriptedDispatcher(channels, channel_enabled=True).dispatch(
        user=SimpleNamespace(id=uuid4(), language="fr"),
        content="Un article sur la voile.",
        task_type=task_type,
        target_id="interest-1",
        metadata={},
        db=db,
        title="LIA",
        push_enabled=push_enabled,
    )


def _channels(choice: ChannelChoice) -> ScriptedChannels:
    return ScriptedChannels(
        archived=True, fcm_success=1, channel_sent=1, message_id=uuid4(), choice=choice
    )


async def test_a_push_switched_off_leaves_nothing_outside_the_app() -> None:
    channels = _channels(ChannelChoice(push=False, toast=True, banner=True))

    result = await _dispatch(channels)

    assert channels.push_links == []  # no device, no ntfy topic
    assert result.fcm_success == 0 and result.channel_sent == 0  # no Telegram
    assert result.archived and result.sse_sent  # the record and the live event stay
    assert result.durably_delivered


async def test_the_banner_keeps_an_archived_notification_only_when_on() -> None:
    kept = _channels(ChannelChoice(push=True, toast=True, banner=True))
    skipped = _channels(ChannelChoice(push=True, toast=True, banner=False))

    first = await _dispatch(kept)
    second = await _dispatch(skipped)

    assert kept.notices == [(NotificationEvent.INTEREST, kept.message_id)]
    assert first.notice_posted is True
    assert skipped.notices == [] and second.notice_posted is False


async def test_nothing_archived_queues_nothing() -> None:
    channels = ScriptedChannels(archived=False, message_id=uuid4())

    result = await _dispatch(channels)

    assert channels.notices == [] and result.notice_posted is False


@pytest.mark.parametrize("toast", [True, False])
async def test_the_live_event_and_the_push_carry_the_same_toast_choice(toast: bool) -> None:
    channels = _channels(ChannelChoice(push=True, toast=toast, banner=False))

    await _dispatch(channels)

    assert [sent.toast for sent in channels.sent] == [toast]
    assert channels.push_toasts == [toast]


async def test_the_callers_veto_wins_over_a_push_switched_on() -> None:
    channels = _channels(ChannelChoice(push=True, toast=True, banner=True))

    result = await _dispatch(channels, push_enabled=False)

    assert channels.push_links == [] and result.channel_sent == 0


async def test_a_notification_outside_the_grid_is_never_queued() -> None:
    channels = _channels(ChannelChoice(push=True, toast=True, banner=True))

    await _dispatch(channels, task_type="live_session")

    assert channels.notices == []


async def test_an_undeclared_task_type_is_refused_outside_production() -> None:
    with pytest.raises(UndeclaredNotificationTaskTypeError):
        await _dispatch(_channels(ChannelChoice(push=True, toast=True, banner=True)), task_type="x")


@pytest.mark.parametrize("banner_offered", [True, False])
def test_counts_only_the_channels_the_person_withheld(
    monkeypatch: pytest.MonkeyPatch, banner_offered: bool
) -> None:
    """The banner an instance does not offer is withheld from everyone: never counted."""
    from prometheus_client import REGISTRY

    from src.core.config import settings
    from src.infrastructure.proactive.channel_decisions import _count_withheld

    monkeypatch.setattr(settings, "notification_banner_enabled", banner_offered)

    def sample(channel: str) -> float:
        value = REGISTRY.get_sample_value(
            "notification_channel_withheld_total", {"event": "sms", "channel": channel}
        )
        return value or 0.0

    before = {channel: sample(channel) for channel in ("push", "toast", "banner")}
    _count_withheld(NotificationEvent.SMS, ChannelChoice(push=False, toast=True, banner=False))

    assert sample("push") - before["push"] == 1
    assert sample("toast") - before["toast"] == 0
    assert sample("banner") - before["banner"] == (1 if banner_offered else 0)
