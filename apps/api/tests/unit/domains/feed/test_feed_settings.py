"""The feed's settings: defaults read from the constants, bounds enforced, the switch declared."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config.feed import FeedSettings
from src.core.constants import (
    FEED_CINEMA_DAYS_DEFAULT,
    FEED_DEPTH_DAYS_CHOICES,
    FEED_DEPTH_DAYS_DEFAULT,
    FEED_ENTRIES_RETENTION_DAYS_DEFAULT,
    FEED_FORCED_REFRESH_MIN_INTERVAL_SECONDS_DEFAULT,
    FEED_KEPT_GRACE_SECONDS_DEFAULT,
    FEED_REFRESH_MINUTES_CHOICES,
    FEED_REFRESH_MINUTES_DEFAULT,
    FEED_RESPONSE_CARDS_MAX_DEFAULT,
    FEED_SOURCE_CAP_DEFAULT,
    FEED_SOURCE_TIMEOUT_SECONDS_DEFAULT,
    FEED_UPCOMING_HOURS_DEFAULT,
)
from src.domains.feature_switches.registry import CAPABILITY_SPECS, PlatformCapability

pytestmark = pytest.mark.unit


def test_the_choices_offered_to_the_person_are_the_owner_s() -> None:
    assert FEED_REFRESH_MINUTES_CHOICES == (15, 30, 60, 240, 720, 1440)
    assert FEED_REFRESH_MINUTES_DEFAULT == 60
    assert FEED_DEPTH_DAYS_CHOICES == (1, 7, 14, 30)
    assert FEED_DEPTH_DAYS_DEFAULT == 14


def test_every_setting_defaults_to_its_constant() -> None:
    settings = FeedSettings()
    assert settings.feed_enabled is True
    assert settings.feed_source_cap == FEED_SOURCE_CAP_DEFAULT
    assert settings.feed_response_cards_max == FEED_RESPONSE_CARDS_MAX_DEFAULT
    assert settings.feed_source_timeout_seconds == FEED_SOURCE_TIMEOUT_SECONDS_DEFAULT
    assert (
        settings.feed_forced_refresh_min_interval_seconds
        == FEED_FORCED_REFRESH_MIN_INTERVAL_SECONDS_DEFAULT
    )
    assert settings.feed_upcoming_hours == FEED_UPCOMING_HOURS_DEFAULT
    assert settings.feed_cinema_days == FEED_CINEMA_DAYS_DEFAULT
    assert settings.feed_entries_retention_days == FEED_ENTRIES_RETENTION_DAYS_DEFAULT
    assert settings.feed_kept_grace_seconds == FEED_KEPT_GRACE_SECONDS_DEFAULT


def test_the_entries_outlive_the_deepest_history_the_person_may_choose() -> None:
    # A key purged while its item is still within the deepest depth would come
    # back « added now »: the retention must cover every depth on offer.
    assert FEED_ENTRIES_RETENTION_DAYS_DEFAULT > max(FEED_DEPTH_DAYS_CHOICES)
    with pytest.raises(ValidationError):
        FeedSettings(feed_entries_retention_days=max(FEED_DEPTH_DAYS_CHOICES))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("feed_source_cap", 0),
        ("feed_response_cards_max", 0),
        ("feed_source_timeout_seconds", 0),
        ("feed_forced_refresh_min_interval_seconds", -1),
        ("feed_upcoming_hours", 0),
        ("feed_cinema_days", 0),
        ("feed_kept_grace_seconds", -1),
    ],
)
def test_a_value_out_of_its_bounds_is_refused(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        FeedSettings.model_validate({field: value})


def test_the_switch_is_a_route_enforced_capability_bound_to_its_flag() -> None:
    spec = CAPABILITY_SPECS[PlatformCapability.FEED]
    assert spec.env_flag == "feed_enabled"
    assert spec.route_enforced is True
