"""« Welcome back » — the first morning after a period away, finding it, re-checking it.

A period away is what covers several days of the calendar: a holiday, a trip, a
leave. The day the person is back, nobody tells them what piled up meanwhile,
and the heartbeat reads the coming events: a period that is over is invisible
to it by construction, like a meeting that ended.

Four rules that are not conventions:

- **a period, not an event**: it covers ``moments_absence_min_days`` calendar
  days at least, and a timed one lasts a whole day at least, so a night shift
  spanning two dates is no absence. Durations are measured on instants, days on
  the person's own dates (ADR-318).
- **its instant is the first day back**: the person's midnight after it, worth
  saying until ``moments_absence_return_window_hours`` into that day; the active
  window still decides when it is said.
- **filed on its last day, while under way**: the pass reads four hours back,
  so a period is filed before it ends, never searched for afterwards.
- **whose absence it is, the model judges**: a period on the calendar may be
  someone else's or a project's; the decision reads its title and stays silent
  when it is not the person's own time away (``moment_kind_lines``). What the
  code can tell is told first: a period that REPEATS (a weekly custody, an
  on-call week) is a routine, and would be welcomed back at every occurrence.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from src.core.config import get_settings
from src.core.constants import MOMENTS_ABSENCE_FILING_HORIZON_HOURS
from src.core.time_utils import resolve_user_timezone
from src.domains.moments.calendar_reading import (
    event_instant,
    is_all_day,
    is_cancelled,
    is_declined_by_self,
)
from src.domains.moments.detection import (
    CALENDAR_REF_KEY,
    CalendarWindow,
    DetectionPass,
    reread_event,
)
from src.domains.moments.models import MomentKind
from src.domains.moments.repository import MomentCandidate
from src.domains.moments.schemas import MomentFacts
from src.domains.shared.text_normalization import fold_email

#: The shortest timed event that may be a period away: a whole day.
_WHOLE_DAY = timedelta(days=1)


def _now() -> datetime:
    """The instant a revalidation runs at (a seam the tests hold still)."""
    return datetime.now(UTC)


def _day_of(field: Any) -> date | None:
    """The bare date of an all-day end, or None when it carries none."""
    if not isinstance(field, Mapping) or not field.get("date"):
        return None
    try:
        return date.fromisoformat(str(field["date"])[:10])
    except ValueError:
        return None


def period_of(event: Mapping[str, Any], user_tz: ZoneInfo) -> tuple[date, date] | None:
    """The person's dates of a period away: its first day, and the first day back.

    Args:
        event: The provider's event.
        user_tz: The person's zone.

    Returns:
        ``(first_day, first_back)``, or None when the event is no period away.
    """
    if is_all_day(event):
        first, back = _day_of(event.get("start")), _day_of(event.get("end"))
    else:
        start = event_instant(event.get("start"), user_tz)
        end = event_instant(event.get("end"), user_tz)
        if start is None or end is None or end - start < _WHOLE_DAY:
            return None
        first = start.astimezone(user_tz).date()
        local_end = end.astimezone(user_tz)
        # Back the day it ends, unless it ends on the stroke of midnight.
        back = local_end.date() + (_WHOLE_DAY if local_end.time() != time.min else timedelta(0))
    if first is None or back is None:
        return None
    if (back - first).days < get_settings().moments_absence_min_days:
        return None
    return first, back


def _instants(back: date, user_tz: ZoneInfo) -> tuple[datetime, datetime]:
    """When the welcome is due (the first day back's midnight) and until when."""
    due_at = datetime.combine(back, time.min, tzinfo=user_tz)
    return due_at, due_at + timedelta(hours=get_settings().moments_absence_return_window_hours)


def _is_away(event: Mapping[str, Any], user: Any) -> bool:
    """Whether the event can be the person's time away.

    Not cancelled, not declined, and not one occurrence of a series: a period
    that repeats is a routine, never an absence.
    """
    if str(event.get("recurringEventId") or "").strip():
        return False
    folded_me = fold_email(str(getattr(user, "email", "") or "")) or None
    return not is_cancelled(event) and not is_declined_by_self(event, folded_me)


def _candidate_for(
    event: Mapping[str, Any],
    window: CalendarWindow,
    *,
    user: Any,
    user_tz: ZoneInfo,
    now: datetime,
) -> MomentCandidate | None:
    """Whether this event is a period away ending soon, and the moment it makes.

    Args:
        event: An event of the pass's window.
        window: The window, for the calendar it was read in.
        user: The account row.
        user_tz: The person's zone.
        now: The instant the pass runs at.

    Returns:
        The candidate, or None.
    """
    event_id = str(event.get("id") or "").strip()
    if not event_id or not _is_away(event, user):
        return None
    period = period_of(event, user_tz)
    if period is None:
        return None
    first, back = period
    due_at, not_after = _instants(back, user_tz)
    if due_at - now > timedelta(hours=MOMENTS_ABSENCE_FILING_HORIZON_HOURS) or now >= not_after:
        return None
    payload: dict[str, Any] = {
        "title": str(event.get("summary") or "")[:200],
        "first_day": first.isoformat(),
        "first_back": back.isoformat(),
    }
    calendar = window.calendar_ref_of(event)
    if calendar is not None:
        payload[CALENDAR_REF_KEY] = calendar
    return MomentCandidate(
        user_id=UUID(str(user.id)),
        kind=MomentKind.ABSENCE_RETURN.value,
        source_ref=event_id,
        due_at=due_at,
        not_after=not_after,
        payload=payload,
    )


async def detect(detection: DetectionPass) -> list[MomentCandidate]:
    """Find the periods away that end soon, each for its first morning back.

    Args:
        detection: The pass, whose calendar read is shared by every kind.

    Returns:
        Candidates for the repository to file, possibly empty.

    Raises:
        SourceNotOpened: No calendar is connected.
        CalendarUnreadable: The calendar could not be read this pass.
    """
    window = await detection.calendar()
    user_tz = resolve_user_timezone(detection.user)
    return [
        candidate
        for event in window.events
        if (
            candidate := _candidate_for(
                event, window, user=detection.user, user_tz=user_tz, now=detection.now
            )
        )
        is not None
    ]


async def revalidate(user: Any, source_ref: str, payload: Mapping[str, Any]) -> MomentFacts:
    """Re-read the period, and say whether the person is back from it now.

    Args:
        user: The account row.
        source_ref: The provider event id.
        payload: What the detector filed: where to re-read it.

    Returns:
        The facts, or ``still_valid=False`` when the period was cancelled,
        declined, deleted, shortened below an absence, or extended past now.

    Raises:
        CalendarUnreadable: The calendar could not be read: said, never a cancel.
    """
    event = await reread_event(user, source_ref, payload)
    if event is None or not _is_away(event, user):
        return MomentFacts(still_valid=False)
    user_tz = resolve_user_timezone(user)
    period = period_of(event, user_tz)
    if period is None:
        return MomentFacts(still_valid=False)
    first, back = period
    due_at, not_after = _instants(back, user_tz)
    now = _now()
    if not due_at <= now < not_after:
        # Extended, it is filed again for its new end; over, the welcome is late.
        return MomentFacts(still_valid=False)
    today = " (today)" if now.astimezone(user_tz).date() == back else ""
    return MomentFacts(
        still_valid=True,
        lines=(
            f'Away: "{str(event.get("summary") or "")[:120]}"',
            f"From {first.isoformat()} to {(back - _WHOLE_DAY).isoformat()} "
            f"({(back - first).days} days)",
            f"First day back: {back.isoformat()}{today}",
        ),
    )
