"""The dispatcher's fourth channel: an e-mail from LIA's own mailbox (spec 2026-12-23).

Every test runs the REAL ``dispatch`` over scripted channels: the e-mail leaves only for
an event the person switched to e-mail, never against its caller's veto, and never for a
notification outside the grid; an e-mail that left is a durable delivery, one that did not
costs the notification none of its other channels.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.llm_usage import LLMUsage
from src.domains.notifications.preferences import ChannelChoice
from src.infrastructure.proactive.notification import NotificationNotDelivered, NotificationResult
from tests.helpers.notifications import ScriptedChannels, ScriptedDispatcher

pytestmark = pytest.mark.unit

_BY_EMAIL = ChannelChoice(push=True, toast=True, banner=True, email=True)
_NOT_BY_EMAIL = ChannelChoice(push=True, toast=True, banner=True)


async def _dispatch(
    channels: ScriptedChannels,
    *,
    task_type: str = "interest",
    push_enabled: bool = True,
    run_id: str | None = "run-7",
    require_durable: bool = False,
    metadata: dict[str, Any] | None = None,
) -> NotificationResult:
    return await ScriptedDispatcher(channels, channel_enabled=True).dispatch(
        user=SimpleNamespace(id=uuid4(), language="fr"),
        content="Un article sur la voile.",
        task_type=task_type,
        target_id="interest-1",
        metadata=metadata if metadata is not None else {},
        db=AsyncMock(spec=AsyncSession),
        title="Voile",
        run_id=run_id,
        push_enabled=push_enabled,
        require_durable=require_durable,
    )


async def test_an_event_switched_to_email_leaves_by_email_once() -> None:
    channels = ScriptedChannels(choice=_BY_EMAIL, message_id=uuid4())

    result = await _dispatch(channels)

    # Its title, its words as the chat shows them, the run whose cost it states, its language.
    assert channels.emails == [("Voile", "Un article sur la voile.", "run-7", "fr")]
    assert result.emailed is True


async def test_an_event_not_switched_to_email_asks_nothing_of_the_mailbox() -> None:
    channels = ScriptedChannels(choice=_NOT_BY_EMAIL)

    result = await _dispatch(channels)

    assert channels.emails == [] and result.emailed is False


async def test_a_caller_that_keeps_the_notification_inside_the_app_sends_no_email() -> None:
    channels = ScriptedChannels(choice=_BY_EMAIL)

    result = await _dispatch(channels, push_enabled=False)

    # Its veto is on everything that leaves the app; the record and the live event stay.
    assert channels.emails == [] and result.emailed is False
    assert result.archived and result.sse_sent


async def test_a_notification_outside_the_grid_never_leaves_by_email() -> None:
    channels = ScriptedChannels(choice=_BY_EMAIL)

    await _dispatch(channels, task_type="live_session")

    assert channels.emails == []


async def test_an_email_that_left_is_a_durable_delivery() -> None:
    channels = ScriptedChannels(archived=False, fcm_success=0, sse=False, choice=_BY_EMAIL)

    result = await _dispatch(channels, require_durable=True)

    assert result.emailed and result.durably_delivered


async def test_an_email_that_did_not_leave_delivers_nothing_by_itself() -> None:
    channels = ScriptedChannels(
        archived=False, fcm_success=0, sse=False, choice=_BY_EMAIL, email_delivered=False
    )

    with pytest.raises(NotificationNotDelivered):
        await _dispatch(channels, require_durable=True)


async def test_an_email_that_did_not_leave_costs_the_other_channels_nothing() -> None:
    channels = ScriptedChannels(
        fcm_success=1, channel_sent=1, choice=_BY_EMAIL, email_delivered=False, message_id=uuid4()
    )

    result = await _dispatch(channels)

    assert result.emailed is False
    assert (result.archived, result.fcm_success, result.channel_sent, result.sse_sent) == (
        True,
        1,
        1,
        True,
    )


async def test_a_notification_with_no_run_names_none() -> None:
    channels = ScriptedChannels(choice=_BY_EMAIL)

    await _dispatch(channels, run_id=None)

    assert channels.emails == [("Voile", "Un article sur la voile.", None, "fr")]
    assert channels.email_usages == [None]


async def test_the_figures_its_message_states_leave_with_the_email() -> None:
    """The proactive runner dispatches BEFORE it writes the run's cost row, and stamps the
    figures on the message it archives: those are what the e-mail can state."""
    channels = ScriptedChannels(choice=_BY_EMAIL)
    stamped = {"run_id": "run-7", "tokens_in": 1_200, "tokens_out": 300, "cost_eur": 0.0042}

    await _dispatch(channels, metadata=stamped)

    assert channels.email_usages == [LLMUsage(tokens_in=1_200, tokens_out=300, cost_eur=0.0042)]


async def test_a_message_that_states_no_figure_leaves_its_run_s_row_to_be_read() -> None:
    channels = ScriptedChannels(choice=_BY_EMAIL)

    await _dispatch(channels, metadata={"run_id": "run-7"})

    assert channels.email_usages == [None]
