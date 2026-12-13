"""A guide's views are computed on absolute instants, in the country's zone, across clock changes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import MEDIA_TV_DAY_REACH_DAYS
from src.domains.media.countries import MEDIA_COUNTRIES
from src.domains.media.tv_windows import (
    TimeSlice,
    covered_days,
    evening_bounds,
    last_reachable_day,
    query_window,
    reachable_days,
    select_late,
    select_prime,
    slice_of,
    tv_day_bounds,
    tv_day_of,
    view_day,
    within_reach,
)
from src.domains.media.views import TvView

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
FRANCE = MEDIA_COUNTRIES["FR"]


@dataclass(frozen=True)
class _Broadcast:
    title: str
    start_at: datetime
    stop_at: datetime


def _paris(day: date, hour: int, minute: int, *, minutes: int, title: str = "") -> _Broadcast:
    start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=PARIS).astimezone(UTC)
    return _Broadcast(
        title or f"{hour:02d}:{minute:02d}", start, start + timedelta(minutes=minutes)
    )


def test_before_six_in_the_morning_it_is_still_yesterday_on_tv() -> None:
    assert tv_day_of(datetime(2026, 11, 27, 4, 59, tzinfo=UTC), PARIS) == date(2026, 11, 26)
    assert tv_day_of(datetime(2026, 11, 27, 5, 0, tzinfo=UTC), PARIS) == date(2026, 11, 27)


@pytest.mark.parametrize(
    ("day", "hours"),
    [
        (date(2026, 11, 26), 24),
        # Autumn: the clocks go back on 25 October 2026, that TV day lasts 25 hours.
        (date(2026, 10, 24), 25),
        # Spring: they go forward on 28 March 2027, that TV day lasts 23 hours.
        (date(2027, 3, 27), 23),
    ],
)
def test_a_tv_day_runs_from_six_to_six_on_its_own_wall_clock(day: date, hours: int) -> None:
    start, end = tv_day_bounds(day, PARIS)
    assert start.astimezone(PARIS).hour == 6
    assert end.astimezone(PARIS).hour == 6
    assert end - start == timedelta(hours=hours)


def test_each_view_reads_its_own_window() -> None:
    now = datetime(2026, 11, 26, 20, 15, tzinfo=UTC)  # 21:15 in Paris
    live = query_window(TvView.LIVE, now=now, zone=PARIS, day=None)
    assert live[0] == now and live[1] > now
    assert query_window(TvView.DAY, now=now, zone=PARIS, day=None) == tv_day_bounds(
        date(2026, 11, 26), PARIS
    )
    assert query_window(TvView.TOMORROW, now=now, zone=PARIS, day=None) == tv_day_bounds(
        date(2026, 11, 27), PARIS
    )
    assert query_window(TvView.GRID, now=now, zone=PARIS, day=date(2026, 11, 29)) == tv_day_bounds(
        date(2026, 11, 29), PARIS
    )
    evening = query_window(TvView.PRIME, now=now, zone=PARIS, day=None)
    assert evening == evening_bounds(date(2026, 11, 26), PARIS)
    assert evening[0].astimezone(PARIS).hour == 18
    assert evening[1].astimezone(PARIS).hour == 1


AUCKLAND = ZoneInfo("Pacific/Auckland")


@pytest.mark.parametrize(
    ("zone", "wall", "tomorrow", "tonight", "today"),
    [
        # The person's calendar names « today » and « tomorrow », the guide's TV day
        # (06:00 to 06:00) only bounds what a day holds; « tonight » is the evening
        # still running until 01:00, then the one ahead (production 2026-12-13, 02:09:
        # « demain soir » read the TV day of the 13th, its own « today »).
        (
            PARIS,
            datetime(2026, 12, 13, 0, 30),
            date(2026, 12, 14),
            date(2026, 12, 12),
            date(2026, 12, 13),
        ),
        (
            PARIS,
            datetime(2026, 12, 13, 2, 9),
            date(2026, 12, 14),
            date(2026, 12, 13),
            date(2026, 12, 13),
        ),
        (
            PARIS,
            datetime(2026, 12, 13, 5, 59),
            date(2026, 12, 14),
            date(2026, 12, 13),
            date(2026, 12, 13),
        ),
        (
            PARIS,
            datetime(2026, 12, 13, 6, 0),
            date(2026, 12, 14),
            date(2026, 12, 13),
            date(2026, 12, 13),
        ),
        (
            PARIS,
            datetime(2026, 12, 12, 23, 0),
            date(2026, 12, 13),
            date(2026, 12, 12),
            date(2026, 12, 12),
        ),
        # Far from UTC, where the calendar day and the UTC day differ.
        (
            AUCKLAND,
            datetime(2026, 12, 13, 2, 9),
            date(2026, 12, 14),
            date(2026, 12, 13),
            date(2026, 12, 13),
        ),
        # The night the clocks go back (25 October 2026 in Paris).
        (
            PARIS,
            datetime(2026, 10, 25, 2, 30),
            date(2026, 10, 26),
            date(2026, 10, 25),
            date(2026, 10, 25),
        ),
    ],
)
def test_relative_days_are_the_persons_calendar_and_tonight_the_evening_ahead(
    zone: ZoneInfo, wall: datetime, tomorrow: date, tonight: date, today: date
) -> None:
    now = wall.replace(tzinfo=zone).astimezone(UTC)

    assert view_day(TvView.TOMORROW, now=now, zone=zone, day=None) == tomorrow
    assert query_window(TvView.TOMORROW, now=now, zone=zone, day=None) == tv_day_bounds(
        tomorrow, zone
    )
    for evening in (TvView.PRIME, TvView.LATE):
        assert query_window(evening, now=now, zone=zone, day=None) == evening_bounds(tonight, zone)
    for whole_day in (TvView.DAY, TvView.GRID):
        assert query_window(whole_day, now=now, zone=zone, day=None) == tv_day_bounds(today, zone)


def test_a_day_the_model_names_wins_and_live_reads_what_airs_now() -> None:
    now = datetime(2026, 12, 13, 2, 9, tzinfo=PARIS).astimezone(UTC)
    named = date(2026, 12, 20)

    assert query_window(TvView.PRIME, now=now, zone=PARIS, day=named) == evening_bounds(
        named, PARIS
    )
    assert query_window(TvView.DAY, now=now, zone=PARIS, day=named) == tv_day_bounds(named, PARIS)
    # What airs at 02:09 belongs to the TV day still running.
    assert view_day(TvView.LIVE, now=now, zone=PARIS, day=None) == date(2026, 12, 12)


def test_the_first_part_is_the_first_long_broadcast_inside_the_country_window() -> None:
    day = date(2026, 11, 26)
    tf1 = [
        _paris(day, 20, 0, minutes=45, title="JT 20h"),  # before the window
        _paris(day, 20, 50, minutes=5, title="Météo"),  # inside, too short
        _paris(day, 21, 10, minutes=110, title="Film"),
        _paris(day, 23, 0, minutes=55, title="Magazine"),
        _paris(day, 23, 55, minutes=60, title="Série"),
        _paris(day + timedelta(days=1), 1, 0, minutes=30, title="Nuit"),
    ]
    arte = [_paris(day, 22, 0, minutes=60, title="Documentaire")]  # no first part in the window
    evening = {"TF1": tf1, "Arte": arte}

    prime = select_prime(evening, FRANCE, PARIS)
    assert {channel: b.title for channel, b in prime.items()} == {"TF1": "Film"}

    late = select_late(evening, prime, FRANCE, PARIS, day)
    assert [b.title for b in late["TF1"]] == ["Magazine", "Série"]
    # Without a first part, the second starts at the end of the window (21:30).
    assert [b.title for b in late["Arte"]] == ["Documentaire"]


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [
        (6, 0, TimeSlice.MORNING),
        (12, 59, TimeSlice.MIDDAY),
        (17, 59, TimeSlice.AFTERNOON),
        (20, 29, TimeSlice.EARLY_EVENING),
        (20, 30, TimeSlice.EVENING),
        (23, 30, TimeSlice.NIGHT),
        (2, 0, TimeSlice.NIGHT),
        (5, 59, TimeSlice.NIGHT),
    ],
)
def test_a_slice_is_read_on_the_local_start_time(
    hour: int, minute: int, expected: TimeSlice
) -> None:
    start = datetime(2026, 11, 26, hour, minute, tzinfo=PARIS)
    assert slice_of(start, PARIS) is expected


SHANGHAI = ZoneInfo("Asia/Shanghai")


def test_a_guide_with_no_known_end_covers_no_day() -> None:
    assert covered_days(None, now=datetime(2026, 11, 26, 12, tzinfo=UTC), zone=PARIS) == []


def test_a_guide_that_ended_covers_no_day() -> None:
    now = datetime(2026, 11, 26, 12, tzinfo=UTC)
    assert covered_days(now - timedelta(minutes=1), now=now, zone=PARIS) == []
    assert covered_days(now, now=now, zone=PARIS) == []


def test_the_days_run_from_today_to_the_tv_day_of_the_last_covered_instant() -> None:
    now = datetime(2026, 11, 26, 12, tzinfo=PARIS).astimezone(UTC)
    # The guide ends at 06:00 on the 29th: its last instant belongs to the TV day of the 28th.
    end = datetime(2026, 11, 29, 6, 0, tzinfo=PARIS).astimezone(UTC)
    assert covered_days(end, now=now, zone=PARIS) == [
        date(2026, 11, 26),
        date(2026, 11, 27),
        date(2026, 11, 28),
    ]


def test_before_six_in_the_morning_the_days_start_at_the_person_s_calendar_today() -> None:
    # Changed on purpose 2026-12-13 (ADR-401 amendment): the page's « today » is the
    # person's calendar, as the model's; the night still airing is the live view's.
    now = datetime(2026, 11, 27, 2, 0, tzinfo=PARIS).astimezone(UTC)
    end = datetime(2026, 11, 27, 23, 0, tzinfo=PARIS).astimezone(UTC)
    assert covered_days(end, now=now, zone=PARIS) == [date(2026, 11, 27)]


@pytest.mark.parametrize(
    ("now", "zone"),
    [
        (datetime(2026, 11, 26, 10, tzinfo=UTC), PARIS),
        # 23:00 UTC is 07:00 the next day in Shanghai: its TV day is a UTC day ahead.
        (datetime(2026, 11, 26, 23, tzinfo=UTC), SHANGHAI),
    ],
)
def test_no_covered_day_lies_beyond_the_day_a_guide_read_may_ask_for(
    now: datetime, zone: ZoneInfo
) -> None:
    far = now + timedelta(days=60)
    days = covered_days(far, now=now, zone=zone)
    assert days[0] == tv_day_of(now, zone)
    assert days[-1] == last_reachable_day(now)
    # The route refuses a day whose UTC midnight is past `now + reach`: every day offered passes.
    assert all(
        datetime.combine(day, datetime.min.time(), UTC)
        <= now + timedelta(days=MEDIA_TV_DAY_REACH_DAYS)
        for day in days
    )
    assert days == [days[0] + timedelta(days=n) for n in range(len(days))]


@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 11, 27, 0, 0, tzinfo=UTC),
        datetime(2026, 11, 27, 3, 0, tzinfo=UTC),
        datetime(2026, 11, 27, 23, 59, tzinfo=UTC),
    ],
)
def test_the_days_a_read_may_ask_for_are_those_the_route_admits(now: datetime) -> None:
    """The tool's day reach and the route's are ONE rule: a day's midnight UTC in reach."""
    first, last = reachable_days(now)

    def midnight(day: date) -> datetime:
        return datetime.combine(day, time(0), UTC)

    assert within_reach(midnight(first), now)
    assert not within_reach(midnight(first - timedelta(days=1)), now)
    assert within_reach(midnight(last), now)
    assert not within_reach(midnight(last + timedelta(days=1)), now)
    assert (last - first).days <= 2 * MEDIA_TV_DAY_REACH_DAYS
