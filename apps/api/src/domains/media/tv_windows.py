"""The TV guide's views, as instants (design 2026-11-26).

Pure arithmetic on absolute instants (ADR-318): a TV day runs from 06:00 to
06:00 in the country's zone, so the day of a clock change lasts 23 or 25 hours
and every bound is computed from the wall time of THAT day, never by adding 24
hours. The evening's first part is, per channel, the first broadcast of at
least ``MEDIA_TV_PRIME_MIN_MINUTES`` starting inside the country's measured
window (``countries.MediaCountry``); its second part is what follows until
01:00.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from typing import Final, Protocol, TypeVar
from zoneinfo import ZoneInfo

from src.core.constants import (
    MEDIA_TV_DAY_REACH_DAYS,
    MEDIA_TV_DAY_START_HOUR,
    MEDIA_TV_LATE_END_HOUR,
    MEDIA_TV_PRIME_MIN_MINUTES,
)
from src.core.local_day import local_today
from src.domains.media.countries import MediaCountry
from src.domains.media.views import TvView


class TimeSlice(StrEnum):
    """Parts of a TV day, by local start time."""

    MORNING = "morning"
    MIDDAY = "midday"
    AFTERNOON = "afternoon"
    EARLY_EVENING = "early_evening"
    EVENING = "evening"
    NIGHT = "night"


#: Local start-time bounds of each slice; the night wraps past midnight.
SLICE_BOUNDS: Final[Mapping[TimeSlice, tuple[time, time]]] = {
    TimeSlice.MORNING: (time(6, 0), time(12, 0)),
    TimeSlice.MIDDAY: (time(12, 0), time(14, 0)),
    TimeSlice.AFTERNOON: (time(14, 0), time(18, 0)),
    TimeSlice.EARLY_EVENING: (time(18, 0), time(20, 30)),
    TimeSlice.EVENING: (time(20, 30), time(23, 30)),
    TimeSlice.NIGHT: (time(23, 30), time(6, 0)),
}

#: The evening a first or second part is looked for in, local wall time.
_EVENING_START: Final = time(18, 0)
_ONE_SECOND: Final = timedelta(seconds=1)


class Timed(Protocol):
    """Anything with absolute start and stop instants."""

    @property
    def start_at(self) -> datetime: ...

    @property
    def stop_at(self) -> datetime: ...


T = TypeVar("T", bound=Timed)


def tv_day_of(instant: datetime, zone: ZoneInfo) -> date:
    """The TV day an instant belongs to (before 06:00 it is still yesterday's)."""
    local = instant.astimezone(zone)
    if local.hour < MEDIA_TV_DAY_START_HOUR:
        return local.date() - timedelta(days=1)
    return local.date()


#: How far from now a guide read may reach, either way (a day, a broadcast's start).
TV_REACH: Final = timedelta(days=MEDIA_TV_DAY_REACH_DAYS)


def within_reach(instant: datetime, now: datetime) -> bool:
    """Whether a guide read may ask for an instant: ``TV_REACH`` either way, ends included.

    The ONE rule of reach: the route refuses past it (a 422), the assistant's tool
    refuses past it with the days it may ask for (``reachable_days``).
    """
    return now - TV_REACH <= instant <= now + TV_REACH


def reachable_days(now: datetime) -> tuple[date, date]:
    """The first and the last day a read may ask for: those whose midnight UTC is in reach.

    Args:
        now: The present.

    Returns:
        ``(first, last)``, both included.
    """
    earliest = (now - TV_REACH).astimezone(UTC)
    first = earliest.date()
    if earliest > datetime.combine(first, time(0), UTC):
        first += timedelta(days=1)
    return first, last_reachable_day(now)


def last_reachable_day(now: datetime) -> date:
    """The last day a guide read may ask for.

    The route refuses a day whose midnight UTC lies past ``now + TV_REACH``; that
    midnight is within reach exactly when the day is at most the UTC date of
    ``now + TV_REACH``.
    """
    return (now + TV_REACH).astimezone(UTC).date()


def covered_days(coverage_end: datetime | None, *, now: datetime, zone: ZoneInfo) -> list[date]:
    """The TV days a guide covers from today on, within the reach a read may ask for.

    Args:
        coverage_end: The end of the guide's last broadcast (exclusive); ``None`` when
            the guide holds none.
        now: The present.
        zone: The guide's zone.

    Returns:
        Consecutive days from the person's calendar today — the page's « today » is
        the one the model reads (``view_day``); the night still airing before 06:00 is
        the live view's — and none when the guide has ended.
    """
    if coverage_end is None or coverage_end <= now:
        return []
    today = local_today(now, zone)
    last = min(tv_day_of(coverage_end - _ONE_SECOND, zone), last_reachable_day(now))
    return [today + timedelta(days=offset) for offset in range((last - today).days + 1)]


def _at(day: date, wall: time, zone: ZoneInfo) -> datetime:
    """The UTC instant of ``wall`` on ``day`` in ``zone`` (a skipped hour moves forward)."""
    return datetime.combine(day, wall, tzinfo=zone).astimezone(UTC)


def tv_day_bounds(day: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """06:00 on ``day`` to 06:00 the next day, as UTC instants."""
    start_wall = time(MEDIA_TV_DAY_START_HOUR)
    return _at(day, start_wall, zone), _at(day + timedelta(days=1), start_wall, zone)


def evening_bounds(day: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """18:00 on ``day`` to 01:00 the next morning: where both evening parts are read."""
    return _at(day, _EVENING_START, zone), _at(
        day + timedelta(days=1), time(MEDIA_TV_LATE_END_HOUR), zone
    )


def tonight_of(instant: datetime, zone: ZoneInfo) -> date:
    """The TV day whose evening is « tonight » at an instant.

    The TV day's own until its evening ends (01:00); past it, the next one's: between 01:00
    and 06:00 the evening just ended is no longer tonight, the one ahead is.
    """
    day = tv_day_of(instant, zone)
    return day if instant < evening_bounds(day, zone)[1] else day + timedelta(days=1)


def view_day(view: TvView, *, now: datetime, zone: ZoneInfo, day: date | None) -> date:
    """The TV day a view reads: the ONE reading of « today », « tomorrow » and « tonight ».

    The words are the person's calendar, the same date a model reads in its prompt;
    the TV day (06:00 to 06:00) only bounds what a day holds. At 02:09 on the 13th,
    « tomorrow » is the 14th: it used to be counted from the TV day, still the 12th,
    and named the 13th, the person's own today (production 2026-12-13). « Tonight »
    is the evening still running until 01:00, then the one ahead (``tonight_of``).

    Args:
        view: The view asked for.
        now: The current instant.
        zone: The guide's zone.
        day: The day a model named, which wins for every view but ``LIVE`` and ``TOMORROW``.

    Returns:
        The TV day whose bounds or evening the view reads.
    """
    if view is TvView.LIVE:
        return tv_day_of(now, zone)
    if view is TvView.TOMORROW:
        return local_today(now, zone) + timedelta(days=1)
    if day is not None:
        return day
    if view in (TvView.PRIME, TvView.LATE):
        return tonight_of(now, zone)
    return local_today(now, zone)


def query_window(
    view: TvView, *, now: datetime, zone: ZoneInfo, day: date | None
) -> tuple[datetime, datetime]:
    """The instants a view reads broadcasts overlapping.

    Args:
        view: The view asked for.
        now: The current instant.
        zone: The country's zone.
        day: The TV day asked for (``DAY``, ``GRID``, ``PRIME``, ``LATE``); see ``view_day``.

    Returns:
        ``(start, end)``: a broadcast is read when it starts before ``end`` and stops after ``start``.
    """
    if view is TvView.LIVE:
        return now, now + _ONE_SECOND
    read = view_day(view, now=now, zone=zone, day=day)
    if view in (TvView.PRIME, TvView.LATE):
        return evening_bounds(read, zone)
    return tv_day_bounds(read, zone)


def _is_prime(broadcast: Timed, country: MediaCountry, zone: ZoneInfo) -> bool:
    if broadcast.stop_at - broadcast.start_at < timedelta(minutes=MEDIA_TV_PRIME_MIN_MINUTES):
        return False
    start = broadcast.start_at.astimezone(zone).time()
    return country.prime_start <= start <= country.prime_end


def select_prime(
    evening: Mapping[str, Sequence[T]], country: MediaCountry, zone: ZoneInfo
) -> dict[str, T]:
    """Each channel's first prime-time broadcast of one evening.

    Args:
        evening: Per channel, its broadcasts of the evening in start order.
        country: The country (its measured window).
        zone: The country's zone.

    Returns:
        Channel → its first-part broadcast; a channel with none is absent.
    """
    selected: dict[str, T] = {}
    for channel, broadcasts in evening.items():
        first = next((b for b in broadcasts if _is_prime(b, country, zone)), None)
        if first is not None:
            selected[channel] = first
    return selected


def select_late(
    evening: Mapping[str, Sequence[T]],
    prime: Mapping[str, T],
    country: MediaCountry,
    zone: ZoneInfo,
    day: date,
) -> dict[str, list[T]]:
    """Each channel's second part: what starts after its first part, until 01:00.

    A channel without a first part starts its second part at the end of the
    country's window.

    Args:
        evening: Per channel, its broadcasts of the evening in start order.
        prime: The first parts (``select_prime``).
        country: The country.
        zone: The country's zone.
        day: The TV day of the evening.

    Returns:
        Channel → its second-part broadcasts; a channel with none is absent.
    """
    end = _at(day + timedelta(days=1), time(MEDIA_TV_LATE_END_HOUR), zone)
    window_end = _at(day, country.prime_end, zone)
    late: dict[str, list[T]] = {}
    for channel, broadcasts in evening.items():
        first = prime.get(channel)
        after = first.stop_at if first is not None else window_end
        following = [b for b in broadcasts if after <= b.start_at < end]
        if following:
            late[channel] = following
    return late


def slice_of(instant: datetime, zone: ZoneInfo) -> TimeSlice:
    """The slice a broadcast starting at ``instant`` belongs to (the night wraps midnight)."""
    wall = instant.astimezone(zone).time()
    for slice_, (start, end) in SLICE_BOUNDS.items():
        if start < end and start <= wall < end:
            return slice_
    return TimeSlice.NIGHT
