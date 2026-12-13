"""The anticipated moments' settings refuse a configuration that silences a kind.

An unanswered invitation is raised from ``MOMENTS_INVITATION_LEAD_HOURS`` before its
start until ``MOMENTS_INVITATION_MIN_NOTICE_MINUTES`` before it. A notice as long as
the lead leaves that window empty, and the kind would never fire, with every gate
green and its switch on: the instance refuses to start on it instead.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.core.config.notifications import NotificationSettings

pytestmark = pytest.mark.unit


def test_the_shipped_defaults_open_a_window() -> None:
    settings = NotificationSettings()

    assert settings.moments_invitation_lead_hours * 60 > (
        settings.moments_invitation_min_notice_minutes
    )


@pytest.mark.parametrize(("lead_hours", "notice_minutes"), [(1, 60), (1, 240), (2, 180)])
def test_a_notice_that_reaches_the_lead_is_refused(lead_hours: int, notice_minutes: int) -> None:
    with pytest.raises(ValidationError, match="MOMENTS_INVITATION_MIN_NOTICE_MINUTES"):
        NotificationSettings(
            moments_invitation_lead_hours=lead_hours,
            moments_invitation_min_notice_minutes=notice_minutes,
        )


def test_a_notice_shorter_than_the_lead_is_accepted() -> None:
    settings = NotificationSettings(
        moments_invitation_lead_hours=1, moments_invitation_min_notice_minutes=59
    )

    assert settings.moments_invitation_min_notice_minutes == 59


class TestTheDetectionClock:
    """A calendar read at most every interval must still see an event that ended meanwhile."""

    def test_an_interval_past_the_lookback_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="MOMENTS_DETECT_INTERVAL_MINUTES"):
            NotificationSettings(
                moments_detect_lookback_minutes=60, moments_detect_interval_minutes=61
            )

    def test_an_interval_within_the_lookback_is_kept(self) -> None:
        kept = NotificationSettings(
            moments_detect_lookback_minutes=60, moments_detect_interval_minutes=60
        )

        assert kept.moments_detect_interval_minutes == 60
