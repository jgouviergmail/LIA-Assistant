"""A person's own alert lead, hours and reminder lead: theirs once set, the instance's until then."""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import (
    MEDIA_AIRING_ALERT_LEAD_HOURS_MAX,
    MEDIA_AIRING_ALERT_LEAD_HOURS_MIN,
    MEDIA_REMINDER_LEAD_MINUTES,
    MEDIA_REMINDER_LEAD_MINUTES_MAX,
)
from src.domains.media.models import MediaPreferences
from src.domains.media.preferences import (
    AlertChoices,
    alert_lead_hours_min,
    effective_alert,
    effective_reminder_lead,
)
from src.domains.media.schemas import MediaPreferencesUpdate

pytestmark = pytest.mark.unit


def _row(**own: object) -> MediaPreferences:
    return MediaPreferences(user_id=uuid4(), **own)


def _instance() -> AlertChoices:
    return AlertChoices(
        lead_hours=settings.media_airing_alert_lead_hours,
        start_hour=settings.media_airing_alert_start_hour,
        end_hour=settings.media_airing_alert_end_hour,
    )


class TestTheAlert:
    def test_a_person_who_set_nothing_has_the_instance_s(self) -> None:
        assert effective_alert(None) == _instance()
        assert effective_alert(_row()) == _instance()

    def test_a_person_s_own_lead_and_hours_are_theirs(self) -> None:
        own = _row(airing_alert_lead_hours=3, airing_alert_start_hour=10, airing_alert_end_hour=23)
        assert effective_alert(own) == AlertChoices(lead_hours=3, start_hour=10, end_hour=23)

    def test_a_lead_of_their_own_leaves_the_hours_to_the_instance(self) -> None:
        chosen = effective_alert(_row(airing_alert_lead_hours=2))
        assert chosen.lead_hours == 2
        assert (chosen.start_hour, chosen.end_hour) == (
            _instance().start_hour,
            _instance().end_hour,
        )

    @pytest.mark.parametrize(
        "own",
        [{"airing_alert_start_hour": 10}, {"airing_alert_end_hour": 23}],
    )
    def test_one_hour_alone_names_no_window(self, own: dict[str, int]) -> None:
        """The hours are a pair: half of one never mixes with half of the instance's."""
        chosen = effective_alert(_row(**own))
        assert (chosen.start_hour, chosen.end_hour) == (
            _instance().start_hour,
            _instance().end_hour,
        )

    def test_a_window_may_wrap_midnight(self) -> None:
        own = _row(airing_alert_start_hour=22, airing_alert_end_hour=6)
        assert (effective_alert(own).start_hour, effective_alert(own).end_hour) == (22, 6)

    @pytest.mark.parametrize(
        ("interval", "minimum"),
        [(5, MEDIA_AIRING_ALERT_LEAD_HOURS_MIN), (60, 1), (61, 2), (180, 3)],
    )
    def test_the_shortest_lead_is_the_sweep_s_step(
        self, monkeypatch: pytest.MonkeyPatch, interval: int, minimum: int
    ) -> None:
        monkeypatch.setattr(settings, "media_airing_alerts_sweep_interval_minutes", interval)
        assert alert_lead_hours_min() == minimum

    def test_a_lead_set_before_the_step_grew_is_held_to_the_step(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An operator widening the sweep's step never leaves a lead no look can honour."""
        monkeypatch.setattr(settings, "media_airing_alerts_sweep_interval_minutes", 180)
        assert effective_alert(_row(airing_alert_lead_hours=1)).lead_hours == 3


class TestTheReminder:
    def test_it_is_the_instance_s_until_the_person_sets_theirs(self) -> None:
        assert effective_reminder_lead(None) == MEDIA_REMINDER_LEAD_MINUTES
        assert effective_reminder_lead(_row()) == MEDIA_REMINDER_LEAD_MINUTES
        assert effective_reminder_lead(_row(reminder_lead_minutes=30)) == 30

    def test_zero_is_a_choice_not_an_absence(self) -> None:
        """« As it starts » is a lead of its own: it never reads as « not set »."""
        assert effective_reminder_lead(_row(reminder_lead_minutes=0)) == 0


class TestWhatAChangeMayCarry:
    def test_the_published_bounds_are_the_ones_a_change_is_held_to(self) -> None:
        for lead in (MEDIA_AIRING_ALERT_LEAD_HOURS_MIN, MEDIA_AIRING_ALERT_LEAD_HOURS_MAX):
            assert (
                MediaPreferencesUpdate(airing_alert_lead_hours=lead).airing_alert_lead_hours == lead
            )
        for minutes in (0, MEDIA_REMINDER_LEAD_MINUTES_MAX):
            assert (
                MediaPreferencesUpdate(reminder_lead_minutes=minutes).reminder_lead_minutes
                == minutes
            )

    def test_a_change_that_names_no_hour_leaves_them_alone(self) -> None:
        change = MediaPreferencesUpdate(airing_alerts=True)
        assert "airing_alert_start_hour" not in change.model_fields_set

    def test_both_hours_null_follow_the_instance_again(self) -> None:
        change = MediaPreferencesUpdate(airing_alert_start_hour=None, airing_alert_end_hour=None)
        assert {"airing_alert_start_hour", "airing_alert_end_hour"} <= change.model_fields_set
