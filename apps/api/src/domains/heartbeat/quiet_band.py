"""The pause a calendar horizon reaches into, and what begins inside it.

A pass runs only inside the person's active window, and each reads the calendar
a few hours ahead. Whatever begins after the window closes and before the first
pass of the next one was therefore never seen before it began: on a 09–22
window with a four-hour horizon, everything from 01:45 to 09:00 (measured
2026-12-08). When the horizon reaches the close it is stretched to the first
pass after the reopening — ONE read, no second request — and what begins in
between is told apart, because no pass will run before it does.

A pause is a span between two instants. The window's bounds are wall hours in
the person's zone: each is placed on its own day there, then compared as an
instant (ADR-318). On a night the clocks change the pause is an hour shorter or
longer than the window's arithmetic says, and an hour the clocks skip is read
with the offset before the change — the rule ``core.wall_time`` states.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, tzinfo
from typing import Any

from src.domains.heartbeat.event_times import begins_by, event_start


@dataclass(frozen=True, slots=True)
class QuietBand:
    """The next span no pass runs in.

    Attributes:
        closes_at: The instant the active window next closes.
        reopens_at: The instant it reopens after that.
        first_pass_by: The latest instant the first pass after the reopening
            runs at — a pass is periodic, so one comes within a period.
    """

    closes_at: datetime
    reopens_at: datetime
    first_pass_by: datetime

    def holds(self, start: datetime | None) -> bool:
        """Whether something starting then begins before a later pass can say so.

        Args:
            start: When it starts, as an instant; None for what has no time of
                day (an all-day event is still true once the window reopens).

        Returns:
            True from the close to the first pass after the reopening, both
            included.
        """
        return start is not None and self.closes_at <= start <= self.first_pass_by


def _next_occurrence(after: datetime, zone: tzinfo, hour: int) -> datetime:
    """The first instant after ``after`` at which a clock in ``zone`` shows ``hour``:00."""
    day = after.astimezone(zone).date()
    today = datetime.combine(day, time(hour), tzinfo=zone).astimezone(UTC)
    if today > after:
        return today
    return datetime.combine(day + timedelta(days=1), time(hour), tzinfo=zone).astimezone(UTC)


def next_quiet_band(
    now: datetime, zone: tzinfo, start_hour: int, end_hour: int, tick: timedelta
) -> QuietBand | None:
    """The next pause of a daily window, as instants.

    Args:
        now: The present instant.
        zone: The person's zone, the one the window's hours are read in.
        start_hour: The window's first hour, inclusive.
        end_hour: The window's last hour, exclusive.
        tick: The period passes run at.

    Returns:
        The pause that follows the window's next close, or None for a window
        that never opens (its two hours are the same), which has no pass at all.
    """
    if start_hour == end_hour:
        return None
    closes_at = _next_occurrence(now, zone, end_hour)
    reopens_at = _next_occurrence(closes_at, zone, start_hour)
    return QuietBand(closes_at=closes_at, reopens_at=reopens_at, first_pass_by=reopens_at + tick)


def calendar_horizon(now: datetime, hours: float, band: QuietBand | None) -> datetime:
    """How far ahead a pass reads the calendar.

    Args:
        now: The present instant.
        hours: The usual horizon.
        band: The next pause, when the window has one.

    Returns:
        The usual horizon, stretched to the first pass after the pause once it
        reaches the close: from then on nothing later can announce what begins
        in between. Never shorter than the usual one.
    """
    usual = now + timedelta(hours=hours)
    if band is None or usual < band.closes_at:
        return usual
    return max(usual, band.first_pass_by)


@dataclass(frozen=True, slots=True)
class CalendarReach:
    """What one pass reads of the calendar, and what it shows of the read.

    Attributes:
        until: The instant the read ends at.
        usual_until: Where it would end with no pause ahead.
        band: The pause it reaches into, when the person's window has one.
        zone: The person's zone, for a start that names none.
    """

    until: datetime
    usual_until: datetime
    band: QuietBand | None
    zone: tzinfo

    def in_pause(self, event: dict[str, Any]) -> bool:
        """Whether an event begins in the pause: it is shown apart, with its bounds."""
        return self.band is not None and self.band.holds(event_start(event.get("start"), self.zone))

    def shows(self, event: dict[str, Any]) -> bool:
        """Whether an event that was read belongs in front of the decision.

        A day-long event past the usual horizon is still true once the window
        reopens: only what BEGINS in the pause is brought forward.
        """
        return self.in_pause(event) or begins_by(event.get("start"), self.zone, self.usual_until)


def calendar_reach(
    now: datetime,
    zone: tzinfo,
    hours: float,
    window: tuple[int, int] | None,
    tick: timedelta,
) -> CalendarReach:
    """What a pass taken now reads of the calendar.

    Args:
        now: The present instant.
        zone: The person's zone.
        hours: The usual horizon.
        window: The person's window ``(first hour, last hour excluded)``, or
            None when their row states none — the read is then the usual one.
        tick: The period passes run at.

    Returns:
        The reach of this pass.
    """
    band = next_quiet_band(now, zone, *window, tick) if window is not None else None
    return CalendarReach(
        until=calendar_horizon(now, hours, band),
        usual_until=now + timedelta(hours=hours),
        band=band,
        zone=zone,
    )


__all__ = ["CalendarReach", "QuietBand", "calendar_horizon", "calendar_reach", "next_quiet_band"]
