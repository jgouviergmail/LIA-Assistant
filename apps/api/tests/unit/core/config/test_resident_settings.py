"""Resident settings: off by default, and every bound one a session can keep."""

import pytest
from pydantic import ValidationError

from src.core.config import settings
from src.core.config.resident import ResidentSettings

pytestmark = pytest.mark.unit


def test_resident_is_off_and_bounded_by_default() -> None:
    s = ResidentSettings()
    assert s.resident_enabled is False
    # The bench (2026-12-22): ten steps are too few once cards are involved.
    assert s.resident_max_steps_per_session >= 12
    assert s.resident_min_rest_seconds < s.resident_max_rest_seconds
    assert s.resident_max_concurrent_sessions == 1


def test_a_minimal_rest_above_the_maximal_one_is_refused() -> None:
    # Both values are legal alone: the refusal is the pair's.
    with pytest.raises(ValidationError, match="RESIDENT_MIN_REST_SECONDS"):
        ResidentSettings(resident_min_rest_seconds=600, resident_max_rest_seconds=300)


def test_one_fixed_rest_is_a_legal_configuration() -> None:
    s = ResidentSettings(resident_min_rest_seconds=300, resident_max_rest_seconds=300)
    assert s.resident_min_rest_seconds == s.resident_max_rest_seconds == 300


def test_rests_of_a_few_seconds_are_accepted_for_a_trial() -> None:
    # A development instance waits real rests of seconds (spec, « The wake »).
    s = ResidentSettings(resident_min_rest_seconds=5, resident_max_rest_seconds=60)
    assert (s.resident_min_rest_seconds, s.resident_max_rest_seconds) == (5, 60)


def test_a_session_too_short_to_act_and_rest_is_refused() -> None:
    with pytest.raises(ValidationError):
        ResidentSettings(resident_max_steps_per_session=3)


def test_the_settings_are_composed() -> None:
    for name in (
        "resident_enabled",
        "resident_sweep_interval_seconds",
        "resident_max_concurrent_sessions",
        "resident_max_steps_per_session",
        "resident_min_rest_seconds",
        "resident_max_rest_seconds",
        "resident_notebook_max_chars",
        "resident_result_max_chars",
        "resident_arrivals_shown",
        "resident_turn_timeout_seconds",
    ):
        assert hasattr(settings, name), name
