"""The airing alert's settings, checked as a matrix (Media, lot I review).

What must hold: an empty window (start and end on the same hour) holds no hour, so it refuses
the boot rather than silencing every alert while the page describes a window; a lead shorter
than the sweep's interval refuses it too, for an airing could enter and leave the lead between
two looks; the shipped defaults and a window wrapping midnight load.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config.media import MediaSettings
from src.core.constants import (
    MEDIA_AIRING_ALERT_END_HOUR_DEFAULT,
    MEDIA_AIRING_ALERT_LEAD_HOURS_DEFAULT,
    MEDIA_AIRING_ALERT_START_HOUR_DEFAULT,
    MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_DEFAULT,
    MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_MAX,
)

pytestmark = pytest.mark.unit


def _settings(**values: int) -> MediaSettings:
    # Only the values a test names: the environment's own never reach this matrix.
    return MediaSettings.model_validate(values)


def test_the_shipped_defaults_load() -> None:
    loaded = _settings()

    assert (
        loaded.media_airing_alert_start_hour,
        loaded.media_airing_alert_end_hour,
        loaded.media_airing_alert_lead_hours,
        loaded.media_airing_alerts_sweep_interval_minutes,
    ) == (
        MEDIA_AIRING_ALERT_START_HOUR_DEFAULT,
        MEDIA_AIRING_ALERT_END_HOUR_DEFAULT,
        MEDIA_AIRING_ALERT_LEAD_HOURS_DEFAULT,
        MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_DEFAULT,
    )


def test_a_window_wrapping_midnight_loads() -> None:
    loaded = _settings(media_airing_alert_start_hour=22, media_airing_alert_end_hour=7)

    assert (loaded.media_airing_alert_start_hour, loaded.media_airing_alert_end_hour) == (22, 7)


@pytest.mark.parametrize("hour", [0, MEDIA_AIRING_ALERT_START_HOUR_DEFAULT, 23])
def test_an_empty_window_refuses_the_boot(hour: int) -> None:
    with pytest.raises(ValidationError, match="an empty window tells nothing"):
        _settings(media_airing_alert_start_hour=hour, media_airing_alert_end_hour=hour)


def test_a_lead_shorter_than_the_interval_refuses_the_boot() -> None:
    interval = MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_MAX
    too_short = interval // 60 - 1

    with pytest.raises(ValidationError, match="must cover at least one"):
        _settings(
            media_airing_alerts_sweep_interval_minutes=interval,
            media_airing_alert_lead_hours=too_short,
        )


def test_a_lead_covering_exactly_one_interval_loads() -> None:
    interval = MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES_MAX

    loaded = _settings(
        media_airing_alerts_sweep_interval_minutes=interval,
        media_airing_alert_lead_hours=interval // 60,
    )

    assert loaded.media_airing_alert_lead_hours * 60 == interval
