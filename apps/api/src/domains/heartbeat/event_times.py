"""When a calendar event starts, read in the person's zone.

Every client answers in one event shape, but not every provider says a zone: a
CalDAV server may answer a bare wall time, which is then the person's own. A
day-long event has no time of day; its day begins at midnight where the person
is. One reading for whoever places an event in time (the departure advice, the
calendar horizon).
"""

from __future__ import annotations

from datetime import date, datetime, time, tzinfo
from typing import Any
from zoneinfo import ZoneInfo


def event_start(dt_field: dict[str, Any] | None, user_tz: tzinfo) -> datetime | None:
    """The instant a TIMED event starts.

    Args:
        dt_field: The provider's start, ``{"dateTime": …}`` with an offset, a
            ``timeZone`` beside a bare wall time, or neither.
        user_tz: The person's zone, read when the start names none.

    Returns:
        An aware datetime, or None for a day-long event or an unreadable start.
    """
    if not dt_field:
        return None
    raw = dt_field.get("dateTime")
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError, TypeError:
        return None
    if parsed.tzinfo is None:
        tz_name = dt_field.get("timeZone")
        try:
            parsed = parsed.replace(tzinfo=ZoneInfo(tz_name) if tz_name else user_tz)
        except KeyError, ValueError:
            parsed = parsed.replace(tzinfo=user_tz)
    return parsed


def _day_start(dt_field: dict[str, Any] | None, user_tz: tzinfo) -> datetime | None:
    """The instant a DAY-LONG event's day begins for the person, or None."""
    try:
        day = date.fromisoformat(str((dt_field or {}).get("date") or ""))
    except ValueError:
        return None
    return datetime.combine(day, time.min, tzinfo=user_tz)


def begins_by(dt_field: dict[str, Any] | None, user_tz: tzinfo, until: datetime) -> bool:
    """Whether an event has begun, or begins, by an instant.

    Args:
        dt_field: The provider's start.
        user_tz: The person's zone.
        until: The instant asked about.

    Returns:
        True as well when the start cannot be read: an event nobody can place
        is shown as it was, never left out on a guess.
    """
    begins = event_start(dt_field, user_tz) or _day_start(dt_field, user_tz)
    return begins is None or begins <= until


__all__ = ["begins_by", "event_start"]
