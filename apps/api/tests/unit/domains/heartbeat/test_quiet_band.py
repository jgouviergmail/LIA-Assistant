"""The pause a calendar horizon reaches into.

A pass runs only inside the person's active window and reads the calendar a few
hours ahead. Measured 2026-12-08 on a 09–22 window with a four-hour horizon:
the last evening pass sees until about 01:45, the first morning pass runs
between 09:00 and 09:30, and nothing that begins in between was ever seen
before it began — the early train, the 08:30 appointment. When the horizon
reaches the close it is stretched to the first pass after the reopening.

Every proof is taken in a zone away from UTC, and one on a night the clocks
change: the pause is a span between two instants, never a count of wall hours.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.domains.heartbeat.quiet_band import calendar_horizon, next_quiet_band

pytestmark = pytest.mark.unit

TICK = timedelta(minutes=30)
TOKYO = ZoneInfo("Asia/Tokyo")  # nine hours ahead of UTC, no clock change
NEW_YORK = ZoneInfo("America/New_York")  # behind UTC, clocks change in March


def _at(zone: ZoneInfo, day: int, hour: int, minute: int = 0, *, month: int = 12) -> datetime:
    """An instant, said as the wall time a person in ``zone`` reads."""
    return datetime(2026, month, day, hour, minute, tzinfo=zone).astimezone(UTC)


class TestTheBand:
    def test_it_runs_from_the_close_to_the_first_pass_after_the_reopening(self) -> None:
        band = next_quiet_band(_at(TOKYO, 8, 21, 30), TOKYO, 9, 22, TICK)

        assert band is not None
        assert band.closes_at == _at(TOKYO, 8, 22)
        assert band.reopens_at == _at(TOKYO, 9, 9)
        assert band.first_pass_by == _at(TOKYO, 9, 9, 30)

    def test_a_window_that_wraps_midnight_pauses_during_the_day(self) -> None:
        band = next_quiet_band(_at(TOKYO, 8, 8), TOKYO, 22, 9, TICK)

        assert band is not None
        assert (band.closes_at, band.reopens_at) == (_at(TOKYO, 8, 9), _at(TOKYO, 8, 22))

    def test_the_night_the_clocks_change_is_one_hour_shorter(self) -> None:
        """08 March 2026, New York: 02:00 becomes 03:00, so 22:00 → 09:00 lasts ten hours."""
        band = next_quiet_band(_at(NEW_YORK, 7, 21, 30, month=3), NEW_YORK, 9, 22, TICK)

        assert band is not None
        assert band.reopens_at - band.closes_at == timedelta(hours=10)
        assert band.reopens_at == datetime(2026, 3, 8, 13, 0, tzinfo=UTC)

    @pytest.mark.parametrize("minute", [0, 10])
    def test_a_close_already_reached_is_not_the_next_one(self, minute: int) -> None:
        """Outside the window, the pause ahead is the one after the NEXT active span."""
        band = next_quiet_band(_at(TOKYO, 8, 22, minute), TOKYO, 9, 22, TICK)

        assert band is not None
        assert (band.closes_at, band.reopens_at) == (_at(TOKYO, 9, 22), _at(TOKYO, 10, 9))

    def test_a_window_that_never_opens_has_no_pause_to_reach(self) -> None:
        assert next_quiet_band(_at(TOKYO, 8, 12), TOKYO, 9, 9, TICK) is None


class TestTheHorizon:
    def test_a_pass_far_from_the_close_keeps_its_usual_horizon(self) -> None:
        now = _at(TOKYO, 8, 14)
        band = next_quiet_band(now, TOKYO, 9, 22, TICK)

        assert calendar_horizon(now, 4, band) == _at(TOKYO, 8, 18)

    def test_a_pass_whose_horizon_reaches_the_close_reads_through_the_pause(self) -> None:
        now = _at(TOKYO, 8, 19)
        band = next_quiet_band(now, TOKYO, 9, 22, TICK)

        assert calendar_horizon(now, 4, band) == _at(TOKYO, 9, 9, 30)

    def test_a_pause_shorter_than_the_horizon_never_shortens_it(self) -> None:
        """Window 10 → 08: a two-hour pause, already inside a four-hour horizon."""
        now = _at(TOKYO, 8, 7)
        band = next_quiet_band(now, TOKYO, 10, 8, TICK)

        assert calendar_horizon(now, 4, band) == _at(TOKYO, 8, 11)

    def test_with_no_pause_the_horizon_is_the_usual_one(self) -> None:
        now = _at(TOKYO, 8, 12)

        assert calendar_horizon(now, 4, None) == _at(TOKYO, 8, 16)


class TestWhatBeginsInThePause:
    @pytest.mark.parametrize(
        ("day", "hour", "minute", "held"),
        [
            (8, 21, 45, False),  # tonight, before the close: a later pass can still say it
            (8, 22, 0, True),  # the close itself
            (9, 6, 10, True),  # the early train
            (9, 9, 30, True),  # the first pass may run at this very minute
            (9, 10, 0, False),  # a morning pass will have run before it
        ],
    )
    def test_a_start_between_the_close_and_the_first_pass(
        self, day: int, hour: int, minute: int, held: bool
    ) -> None:
        band = next_quiet_band(_at(TOKYO, 8, 21, 30), TOKYO, 9, 22, TICK)

        assert band is not None
        assert band.holds(_at(TOKYO, day, hour, minute)) is held
