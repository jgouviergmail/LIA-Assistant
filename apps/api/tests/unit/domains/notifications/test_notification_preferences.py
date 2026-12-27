"""What a stored preference means (ADR-406): overrides only, every channel ON by default.

The stored object holds what the person CHANGED; a missing key is the default (the
owner's decision Q1: push, toast and banner on). A value LIA did not write — a
string, a number, an unknown channel — never silences anything: it is ignored, and
the default stands.
"""

from __future__ import annotations

import pytest

from src.domains.notifications.preferences import ChannelChoice, choice_from
from src.domains.shared.notification_events import NotificationChannel, NotificationEvent

pytestmark = pytest.mark.unit

ALL_ON = ChannelChoice(push=True, toast=True, banner=True)


def test_nothing_stored_means_every_channel_on() -> None:
    assert choice_from(None, NotificationEvent.INTEREST) == ALL_ON
    assert choice_from({}, NotificationEvent.INTEREST) == ALL_ON


def test_an_override_changes_its_channel_and_nothing_else() -> None:
    stored = {"interest": {"push": False}, "sms": {"banner": False}}

    assert choice_from(stored, NotificationEvent.INTEREST) == ChannelChoice(
        push=False, toast=True, banner=True
    )
    assert choice_from(stored, NotificationEvent.SMS) == ChannelChoice(
        push=True, toast=True, banner=False
    )
    assert choice_from(stored, NotificationEvent.REMINDER) == ALL_ON


@pytest.mark.parametrize(
    "stored",
    [
        {"interest": {"push": "false"}},
        {"interest": {"push": 0}},
        {"interest": {"push": None}},
        {"interest": ["push"]},
        {"interest": False},
        {"interest": {"sound": False}},
    ],
)
def test_a_value_lia_did_not_write_never_silences(stored: dict[str, object]) -> None:
    assert choice_from(stored, NotificationEvent.INTEREST) == ALL_ON


def test_a_choice_answers_for_each_channel() -> None:
    choice = ChannelChoice(push=False, toast=True, banner=False, email=True)

    assert {channel: choice.allows(channel) for channel in NotificationChannel} == {
        NotificationChannel.PUSH: False,
        NotificationChannel.TOAST: True,
        NotificationChannel.BANNER: False,
        NotificationChannel.EMAIL: True,
    }
