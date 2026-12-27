"""How long a resident rests, and when it wakes (spec 2026-12-22, « The session », « The wake »).

A rest it asked for is held between the two bounds the charter publishes; a session that
ended without one rests the minimum, doubled for each session failed in a row, up to the
maximum. The wake is an absolute instant: a rest that crosses a clock change lasts what it
says.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.domains.resident.rest import failures_after, held_rest, next_wake
from src.domains.resident.vocabulary import SessionEnd

pytestmark = pytest.mark.unit


class TestTheRestHeld:
    def test_a_rest_is_held_between_its_bounds(self) -> None:
        assert held_rest(5, 0, minimum=900, maximum=3600) == 900
        assert held_rest(999_999, 0, minimum=900, maximum=3600) == 3600

    def test_a_rest_within_its_bounds_is_the_one_asked(self) -> None:
        assert held_rest(1200, 0, minimum=900, maximum=3600) == 1200
        assert held_rest(900, 0, minimum=900, maximum=3600) == 900
        assert held_rest(3600, 0, minimum=900, maximum=3600) == 3600

    @pytest.mark.parametrize("asked", [0, -1, -86_400])
    def test_a_rest_of_nothing_or_less_is_the_minimum(self, asked: int) -> None:
        assert held_rest(asked, 0, minimum=900, maximum=3600) == 900
        # Asked, even for nothing: what failed before lengthens nothing.
        assert held_rest(asked, 3, minimum=900, maximum=3600) == 900

    def test_a_count_below_nothing_is_no_failure(self) -> None:
        assert held_rest(None, -2, minimum=900, maximum=3600) == 900

    def test_no_rest_asked_is_the_minimum(self) -> None:
        assert held_rest(None, 0, minimum=900, maximum=7200) == 900

    def test_failures_in_a_row_lengthen_the_rest_up_to_the_maximum(self) -> None:
        assert held_rest(None, 1, minimum=900, maximum=7200) == 1800
        assert held_rest(None, 2, minimum=900, maximum=7200) == 3600
        assert held_rest(None, 3, minimum=900, maximum=7200) == 7200
        assert held_rest(None, 9, minimum=900, maximum=7200) == 7200

    def test_a_doubling_that_passes_the_maximum_stops_at_it(self) -> None:
        assert held_rest(None, 2, minimum=900, maximum=3000) == 3000

    def test_any_number_of_failures_is_answered_at_once(self) -> None:
        assert held_rest(None, 10**9, minimum=5, maximum=604_800) == 604_800

    def test_a_rest_asked_is_held_to_its_bounds_whatever_failed_before(self) -> None:
        # A session that rested ended well: what failed before it lengthens nothing.
        assert held_rest(1200, 4, minimum=900, maximum=3600) == 1200

    def test_equal_bounds_leave_one_rest(self) -> None:
        assert held_rest(10, 0, minimum=60, maximum=60) == 60
        assert held_rest(None, 5, minimum=60, maximum=60) == 60


class TestTheWake:
    def test_the_wake_is_the_rest_after_now(self) -> None:
        now = datetime(2027, 1, 12, 8, 0, tzinfo=UTC)

        assert next_wake(now, 900) == now + timedelta(minutes=15)

    def test_a_rest_across_a_clock_change_lasts_what_it_says(self) -> None:
        """01:30 in Paris the night clocks jump from 02:00 to 03:00: two hours later is 04:30."""
        paris = ZoneInfo("Europe/Paris")
        now = datetime(2027, 3, 28, 1, 30, tzinfo=paris)

        wake = next_wake(now, 7200)

        assert wake == datetime(2027, 3, 28, 2, 30, tzinfo=UTC)
        assert wake.astimezone(paris).strftime("%H:%M") == "04:30"
        assert wake.tzinfo is UTC

    def test_a_rest_across_the_autumn_change_lasts_what_it_says_too(self) -> None:
        """02:30 in Auckland before the clocks fall back from 03:00 to 02:00: one hour later is 02:30 again."""
        auckland = ZoneInfo("Pacific/Auckland")
        now = datetime(2027, 4, 4, 2, 30, tzinfo=auckland)  # the first 02:30, still NZDT

        wake = next_wake(now, 3600)

        assert wake - now.astimezone(UTC) == timedelta(hours=1)
        assert wake.astimezone(auckland).strftime("%H:%M") == "02:30"

    def test_an_instant_with_no_zone_is_refused(self) -> None:
        with pytest.raises(ValueError, match="aware"):
            next_wake(datetime(2027, 1, 12, 8, 0), 900)  # noqa: DTZ001 — the refusal under test


class TestFailuresInARow:
    @pytest.mark.parametrize("ending", [SessionEnd.RESTED, SessionEnd.STEP_CAP])
    def test_a_session_that_acted_to_its_end_clears_them(self, ending: SessionEnd) -> None:
        assert failures_after(ending, 3) == 0

    @pytest.mark.parametrize(
        "ending",
        [SessionEnd.FAILED, SessionEnd.REFUSED, SessionEnd.TRUNCATED, SessionEnd.NO_GESTURE],
    )
    def test_a_session_its_model_did_not_carry_through_adds_one(self, ending: SessionEnd) -> None:
        assert failures_after(ending, 3) == 4

    @pytest.mark.parametrize(
        "ending", [SessionEnd.QUOTA_BLOCKED, SessionEnd.STOPPED, SessionEnd.ABANDONED]
    )
    def test_a_session_ended_from_outside_changes_nothing(self, ending: SessionEnd) -> None:
        assert failures_after(ending, 3) == 3

    def test_every_ending_is_decided(self) -> None:
        for ending in SessionEnd:
            assert failures_after(ending, 0) in (0, 1)
