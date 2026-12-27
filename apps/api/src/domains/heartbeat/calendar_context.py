"""The calendar a heartbeat pass reads — one reading, for every question asked of it.

Two questions read the person's calendar during a pass: the decision's context
(``ContextAggregator``), and, when the person is writing to LIA, whether a
departure advice is due — the one thing allowed past the activity cooldown
(``departure.departure_due``). Both read it HERE, so the pass the second one
admits finds exactly the advice that admitted it.

Moved out of the aggregator unchanged (2026-12-08): the window of the person's
notifications, the local rendering of an event's time, and the read itself.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from src.core.constants import (
    CALENDAR_WINDOW_READ_MAX,
    HEARTBEAT_CONTEXT_CALENDAR_EVENTS_MAX,
    HEARTBEAT_WORK_AHEAD_EVENTS_MAX,
)
from src.domains.connectors.clients.calendar_lists import read_owned_events
from src.domains.connectors.clients.event_order import soonest_first
from src.domains.heartbeat.context_sources import resolve_user_tz
from src.domains.heartbeat.event_times import begins_by
from src.domains.heartbeat.quiet_band import CalendarReach, calendar_reach
from src.domains.push_channels.wake import WakePayload


def window_of(user: Any) -> tuple[int, int] | None:
    """The person's notification window, or None when their row states none.

    Returns:
        ``(first hour inclusive, last hour exclusive)`` in their own zone — the
        two hours the eligibility check reads. A value that is not an hour is
        not guessed: the decision is then told nothing about a window.
    """
    start = getattr(user, "heartbeat_notify_start_hour", None)
    end = getattr(user, "heartbeat_notify_end_hour", None)
    return (start, end) if type(start) is int and type(end) is int else None


def format_event_time(dt_field: dict[str, Any] | None, user_tz: ZoneInfo) -> str:
    """Convert a calendar event start/end dict to a human-readable local time.

    Handles all three providers:
    - Google:    {"dateTime": "2026-03-15T14:00:00+01:00"}  (offset in string)
    - Microsoft: {"dateTime": "2026-03-15T10:00:00", "timeZone": "Europe/Paris"}
    - Apple:     {"dateTime": "2026-03-15T15:00:00"}  (CalDAV: may be naive)
    - All-day:   {"date": "2026-03-15"}

    Naive datetimes (no offset, no timeZone field) are assumed to be in the
    user's local timezone, which is the correct default for CalDAV servers that
    return local times without TZID.

    Returns a compact string in the user's timezone:
    - Today's events: '15:00'
    - Other days: '2026-03-16 09:00'
    - All-day: '2026-03-15 (all day)'
    - Missing data: '?'
    """
    if not dt_field:
        return "?"

    # All-day event
    date_str = dt_field.get("date")
    if date_str and not dt_field.get("dateTime"):
        return f"{date_str} (all day)"

    raw = dt_field.get("dateTime")
    if not raw:
        return "?"

    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))

        # Naive datetime: use explicit timeZone field (Microsoft) or user tz (CalDAV)
        if dt.tzinfo is None:
            event_tz_str = dt_field.get("timeZone")
            if event_tz_str:
                try:
                    event_tz = ZoneInfo(event_tz_str)
                except KeyError, ValueError:
                    event_tz = user_tz
            else:
                event_tz = user_tz
            dt = dt.replace(tzinfo=event_tz)

        local_dt = dt.astimezone(user_tz)
        now_local = datetime.now(user_tz)
        # Include date when the event is not today
        if local_dt.date() != now_local.date():
            return local_dt.strftime("%Y-%m-%d %H:%M")
        return local_dt.strftime("%H:%M")
    except ValueError, OverflowError, TypeError:
        return str(raw)


async def read_calendar_events(
    user_id: UUID,
    user: Any,
    settings: Any,
    wake: WakePayload | None = None,
    *,
    ahead_days: int = 0,
) -> list[dict[str, Any]] | None:
    """Fetch upcoming calendar events from the active provider (Google, Apple, or Microsoft).

    Uses dynamic provider resolution to support both Google Calendar and
    Apple Calendar. Resolves the user's preferred default calendar from
    connector preferences.

    Args:
        user_id: Whose calendar.
        user: The account row (zone, notification window).
        settings: The application settings.
        wake: The push wake being served (ADR-261): the events it already
            fetched are merged in.
        ahead_days: While the heartbeat's work is on, the days of agenda read beyond
            the usual reach, in the SAME one request (ADR-414): those events follow the
            others, marked ``ahead`` — to prepare for, never to announce.

    Returns:
        List of event dicts or None if unavailable.
    """
    from src.domains.connectors.calendar_access import (
        CalendarAccess,
        open_active_calendar,
    )

    # Provider resolution, credentials, client and the deterministic
    # transport close all live in ``open_active_calendar`` (C8 leak class):
    # this surface, the briefing and the moment detector share one door.
    async with open_active_calendar(user_id) as access:
        if not isinstance(access, CalendarAccess):
            return None

        now = datetime.now(UTC)
        # Same source as the aggregator's time context: display, and the window's hours.
        user_tz = resolve_user_tz(user)
        # A pass whose horizon reaches the window's close reads through the
        # pause, in the SAME one read: nothing later can announce what
        # begins before the first pass of the next window (``quiet_band``).
        reach = calendar_reach(
            now,
            user_tz,
            settings.heartbeat_context_calendar_hours,
            window_of(user),
            timedelta(minutes=settings.heartbeat_notification_interval_minutes),
        )

        ahead_until = now + timedelta(days=ahead_days)
        # Every calendar the account owns, the default first: an invitation
        # sits in the main calendar (``calendar_lists``, owner rule 2026-11-15).
        owned = await read_owned_events(
            access.client,
            access.calendar_id,
            [(now.isoformat(), max(reach.until, ahead_until).isoformat())],
            bound=CALENDAR_WINDOW_READ_MAX,
            fields=["id", "summary", "start", "end", "location"],
        )

        from src.domains.heartbeat.wake_context import merge_wake_events

        # The soonest of what is SHOWN: what the reach leaves out takes no place.
        shown = [e for e in owned.events if reach.shows(e)]
        soonest = soonest_first(shown)[:HEARTBEAT_CONTEXT_CALENDAR_EVENTS_MAX]
        events = merge_wake_events(wake, soonest) + _ahead_of(
            owned.events, reach, user_tz, ahead_until
        )
        if not events:
            return None

        # Extract minimal event data for the prompt, converting times to user timezone
        return [
            {
                "summary": e.get("summary", "Untitled"),
                "start": format_event_time(e.get("start"), user_tz),
                "end": format_event_time(e.get("end"), user_tz),
                "location": e.get("location"),
                # The provider's own instants (P6): the departure second
                # pass places the event in time; the prompt renderer
                # ignores them.
                "start_raw": e.get("start"),
                "end_raw": e.get("end"),
                # Shown apart, with the pause's bounds (``context_prompt``).
                **({"in_pause": True} if reach.in_pause(e) else {}),
                # The days ahead, shown apart again: to prepare for, never to announce.
                **({"ahead": True} if e.get(_AHEAD) else {}),
            }
            for e in events
        ]


#: How an event read beyond the usual reach is marked while it travels to the rendering.
_AHEAD = "_heartbeat_ahead"


def _ahead_of(
    events: list[dict[str, Any]], reach: CalendarReach, zone: ZoneInfo, until: datetime
) -> list[dict[str, Any]]:
    """The events the reach leaves out that begin before ``until``: the soonest, marked.

    Args:
        events: Every event the one request read.
        reach: What the pass shows of it.
        zone: The person's zone, for a start that names none.
        until: The end of the days ahead (the usual reach's end without the work).

    Returns:
        At most ``HEARTBEAT_WORK_AHEAD_EVENTS_MAX`` of them, soonest first, each carrying
        the mark; none when no day ahead was asked.
    """
    ahead = [e for e in events if not reach.shows(e) and begins_by(e.get("start"), zone, until)]
    return [{**e, _AHEAD: True} for e in soonest_first(ahead)[:HEARTBEAT_WORK_AHEAD_EVENTS_MAX]]
