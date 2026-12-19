"""The feed preferences: strict when asked, tolerant when read back (ADR-422)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from src.core.constants import (
    FEED_DEPTH_DAYS_CHOICES,
    FEED_DEPTH_DAYS_DEFAULT,
    FEED_REFRESH_MINUTES_CHOICES,
    FEED_REFRESH_MINUTES_DEFAULT,
)
from src.domains.feed.constants import FeedGround, FeedKind
from src.domains.feed.preferences import (
    FeedPreferences,
    FeedPreferencesUpdate,
    read_feed_preferences,
)

pytestmark = pytest.mark.unit


def test_never_chosen_reads_as_the_owner_s_defaults() -> None:
    preferences = read_feed_preferences(None)
    assert preferences.refresh_minutes == FEED_REFRESH_MINUTES_DEFAULT
    assert preferences.depth_days == FEED_DEPTH_DAYS_DEFAULT
    assert preferences.hidden_kinds == ()
    assert preferences.seen_at is None


def test_a_stored_value_outside_the_choices_falls_back_to_its_default_alone() -> None:
    preferences = read_feed_preferences({"refresh_minutes": 7, "depth_days": 30})
    assert preferences.refresh_minutes == FEED_REFRESH_MINUTES_DEFAULT
    assert preferences.depth_days == 30


def test_an_unknown_stored_kind_is_dropped_and_the_rest_kept_in_canonical_order() -> None:
    preferences = read_feed_preferences({"hidden_kinds": ["news", "gone", "email", "news"]})
    assert preferences.hidden_kinds == (FeedKind.EMAIL, FeedKind.NEWS)


def test_unreadable_shapes_never_break_the_read() -> None:
    assert read_feed_preferences({"hidden_kinds": "email", "seen_at": "yesterday"}) == (
        FeedPreferences()
    )
    assert read_feed_preferences(["not", "a", "mapping"]) == FeedPreferences()
    # An unhashable element (a JSON object) is dropped, never a TypeError.
    assert read_feed_preferences({"hidden_kinds": [{"kind": "email"}, ["news"], "sms"]}) == (
        FeedPreferences(hidden_kinds=(FeedKind.SMS,))
    )
    # A naive instant cannot say when it was: dropped, never guessed.
    assert read_feed_preferences({"seen_at": "2026-12-14T09:30:00"}).seen_at is None


def test_a_stored_instant_is_read_back_aware() -> None:
    seen = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)
    assert read_feed_preferences({"seen_at": seen.isoformat()}).seen_at == seen


@pytest.mark.parametrize("value", [0, 1, 45, 61, 1441])
def test_the_request_refuses_an_interval_outside_the_choices(value: int) -> None:
    assert value not in FEED_REFRESH_MINUTES_CHOICES
    with pytest.raises(ValidationError):
        FeedPreferencesUpdate(refresh_minutes=value)


@pytest.mark.parametrize("value", [0, 2, 15, 31])
def test_the_request_refuses_a_depth_outside_the_choices(value: int) -> None:
    assert value not in FEED_DEPTH_DAYS_CHOICES
    with pytest.raises(ValidationError):
        FeedPreferencesUpdate(depth_days=value)


def test_the_request_refuses_an_unknown_kind_a_repeated_one_and_an_unknown_key() -> None:
    with pytest.raises(ValidationError):
        FeedPreferencesUpdate.model_validate({"hidden_kinds": ["gone"]})
    with pytest.raises(ValidationError):
        FeedPreferencesUpdate.model_validate({"hidden_kinds": ["email", "email"]})
    with pytest.raises(ValidationError):
        FeedPreferencesUpdate.model_validate({"refresh": 60})


def test_every_choice_is_accepted() -> None:
    for minutes in FEED_REFRESH_MINUTES_CHOICES:
        assert FeedPreferencesUpdate(refresh_minutes=minutes).refresh_minutes == minutes
    for days in FEED_DEPTH_DAYS_CHOICES:
        assert FeedPreferencesUpdate(depth_days=days).depth_days == days


def test_every_kind_has_a_ground_the_owner_s_defaults_before_the_person_chose() -> None:
    grounds = FeedPreferences().grounds

    assert list(grounds) == list(FeedKind)
    assert (
        grounds[FeedKind.INITIATIVE],
        grounds[FeedKind.REMINDER],
        grounds[FeedKind.DISCUSSION],
        grounds[FeedKind.NEWS],
    ) == (FeedGround.RED, FeedGround.RED, FeedGround.BLUE, FeedGround.NONE)


def test_a_stored_ground_wins_over_its_default_and_an_unreadable_one_is_dropped() -> None:
    read = read_feed_preferences(
        {
            "grounds": {
                "news": "green",
                "initiative": "none",
                "ghost": "red",
                "email": "purple",
                "sms": 3,
            }
        }
    )

    assert read.grounds[FeedKind.NEWS] is FeedGround.GREEN
    # « None » chosen over a default is a choice, kept.
    assert read.grounds[FeedKind.INITIATIVE] is FeedGround.NONE
    assert read.grounds[FeedKind.REMINDER] is FeedGround.RED
    assert read.grounds[FeedKind.EMAIL] is FeedGround.NONE
    assert read.grounds[FeedKind.SMS] is FeedGround.NONE


def test_the_request_refuses_an_unknown_ground_or_kind() -> None:
    with pytest.raises(ValidationError):
        FeedPreferencesUpdate.model_validate({"grounds": {"news": "pink"}})
    with pytest.raises(ValidationError):
        FeedPreferencesUpdate.model_validate({"grounds": {"ghost": "blue"}})
    assert FeedPreferencesUpdate.model_validate({"grounds": {"news": "yellow"}}).grounds == {
        FeedKind.NEWS: FeedGround.YELLOW
    }
