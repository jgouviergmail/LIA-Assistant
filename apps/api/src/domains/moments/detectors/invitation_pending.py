"""« An invitation you have not answered starts soon » — finding it, re-checking it.

Someone invited the person, the start nears, and no answer left: the organiser is
waiting, and the person may simply not have seen it. Nothing else says so: the
heartbeat reads the coming events but not whether the person answered one, and
its calendar alert comes in the last hour, too late to plan around.

Four rules that are not conventions:

- **only an invitation still waiting for the person's own answer**, read through
  the one door every provider's answer goes through (``own_answer``): an event
  they organise has none, an event inviting only others has none.
- **only while answering still helps**: from ``moments_invitation_lead_hours``
  before its start until ``moments_invitation_min_notice_minutes`` before it.
- **one series, one question**: the occurrences of a recurring invitation share
  one identity, so a daily meeting nobody answered is raised once, not daily.
- **its instant is the event's**: ``due_at`` is its start less the lead, the same
  at every pass, so a moment cancelled because its event moved is filed again
  only at the event's NEW instant (``MomentRepository.insert_candidates``).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final
from uuid import UUID
from zoneinfo import ZoneInfo

from src.core.config import get_settings
from src.core.time_utils import resolve_user_timezone
from src.domains.connectors.clients.calendar_answers import own_answer
from src.domains.moments.calendar_reading import event_instant, is_cancelled
from src.domains.moments.detection import (
    CALENDAR_REF_KEY,
    CalendarWindow,
    DetectionPass,
    reread_event,
)
from src.domains.moments.models import MomentKind
from src.domains.moments.repository import MomentCandidate
from src.domains.moments.schemas import MomentFacts

#: The answer of an invitation nobody answered yet, in Google's words.
_WAITING: Final = "needsAction"

#: What prefixes the identity of an occurrence's series.
_SERIES_PREFIX: Final = "series:"

#: Under this, a duration is said in minutes; at or above it, in hours.
_HOURS_FROM: Final = timedelta(hours=2)


def _now() -> datetime:
    """The instant a revalidation runs at (a seam the tests hold still)."""
    return datetime.now(UTC)


def start_of(event: Mapping[str, Any], user_tz: ZoneInfo) -> datetime | None:
    """When an event starts: its instant, or the person's midnight for an all-day one.

    Args:
        event: The provider's event.
        user_tz: The person's zone, for a naive or an all-day start.

    Returns:
        The aware instant, or None when the start cannot be read.
    """
    instant = event_instant(event.get("start"), user_tz)
    if instant is not None:
        return instant
    field = event.get("start")
    if not isinstance(field, Mapping) or not field.get("date"):
        return None
    try:
        day = date.fromisoformat(str(field["date"])[:10])
    except ValueError:
        return None
    return datetime.combine(day, time.min, tzinfo=user_tz)


def _waits_for_answer(event: Mapping[str, Any]) -> bool:
    """Whether the person is invited and has not answered: never when cancelled."""
    return not is_cancelled(event) and own_answer(event) == _WAITING


def _identity(event: Mapping[str, Any]) -> str:
    """What the moment is about: the series of an occurrence, else the event."""
    series = str(event.get("recurringEventId") or "").strip()
    return f"{_SERIES_PREFIX}{series}" if series else str(event.get("id") or "").strip()


def _window_of(start: datetime) -> tuple[datetime, datetime]:
    """When raising this invitation helps: from the lead before its start to the notice."""
    settings = get_settings()
    return (
        start - timedelta(hours=settings.moments_invitation_lead_hours),
        start - timedelta(minutes=settings.moments_invitation_min_notice_minutes),
    )


def _candidate_for(
    event: Mapping[str, Any],
    window: CalendarWindow,
    *,
    user_id: UUID,
    user_tz: ZoneInfo,
    now: datetime,
) -> MomentCandidate | None:
    """Whether this event is an invitation to raise now, and the moment it makes.

    Args:
        event: An event of the pass's window.
        window: The window, for the calendar it was read in.
        user_id: Whose moment.
        user_tz: The person's zone.
        now: The instant the pass runs at.

    Returns:
        The candidate, or None when it is no invitation to raise now.
    """
    event_id = str(event.get("id") or "").strip()
    if not event_id or not _waits_for_answer(event):
        return None
    start = start_of(event, user_tz)
    if start is None:
        return None
    due_at, not_after = _window_of(start)
    if not due_at <= now < not_after:
        return None
    payload: dict[str, Any] = {
        "event_id": event_id,
        "title": str(event.get("summary") or "")[:200],
        "start": start.astimezone(UTC).isoformat(),
    }
    calendar = window.calendar_ref_of(event)
    if calendar is not None:
        payload[CALENDAR_REF_KEY] = calendar
    return MomentCandidate(
        user_id=user_id,
        kind=MomentKind.INVITATION_PENDING.value,
        source_ref=_identity(event),
        due_at=due_at,
        not_after=not_after,
        payload=payload,
    )


async def detect(detection: DetectionPass) -> list[MomentCandidate]:
    """Find the invitations this account has not answered and that start soon.

    Args:
        detection: The pass, whose calendar read is shared by every kind.

    Returns:
        Candidates for the repository to file, possibly empty.

    Raises:
        SourceNotOpened: No calendar is connected.
        CalendarUnreadable: The calendar could not be read this pass.
    """
    window = await detection.calendar()
    user_id = UUID(str(detection.user.id))
    user_tz = resolve_user_timezone(detection.user)
    return [
        candidate
        for event in window.events
        if (
            candidate := _candidate_for(
                event, window, user_id=user_id, user_tz=user_tz, now=detection.now
            )
        )
        is not None
    ]


def _first_name(entry: Mapping[str, Any] | None) -> str:
    """A person's first name when the provider gave a name: never an address."""
    display = str((entry or {}).get("displayName") or "").strip()
    return display.split(" ")[0] if display else "someone"


def _in(delta: timedelta) -> str:
    """How soon, said the way a reminder says it."""
    minutes = max(int(delta.total_seconds() // 60), 0)
    if delta < _HOURS_FROM:
        return f"in {minutes} minutes"
    return f"in about {minutes // 60} hours"


def _fact_lines(
    event: Mapping[str, Any], start: datetime, *, now: datetime, user_tz: ZoneInfo
) -> tuple[str, ...]:
    """What the decision reads: the invitation, its start, who invites it, where.

    First names only, as the meeting follow-up: enough for « Marc's budget
    review », and no address a sentence would never use. No count of the other
    guests: Graph marks no attendee as the person, so a mailbox address other
    than the account's would count the person among them — a fact that lies.
    """
    local = start.astimezone(user_tz)
    when = (
        f"{local:%Y-%m-%d}, all day"
        if event_instant(event.get("start"), user_tz) is None
        else f"{local:%Y-%m-%d %H:%M}"
    )
    lines = [
        f'Invitation: "{str(event.get("summary") or "")[:120]}"',
        f"Starts: {when} (their local time), {_in(start - now)}",
        f"Invited by: {_first_name(event.get('organizer'))}",
    ]
    location = str(event.get("location") or "").strip()
    if location:
        lines.append(f"Where: {location[:120]}")
    return tuple(lines)


async def revalidate(user: Any, source_ref: str, payload: Mapping[str, Any]) -> MomentFacts:
    """Re-read the invitation, and say whether it is still one to raise now.

    Args:
        user: The account row.
        source_ref: The event id, or its series' identity.
        payload: What the detector filed: the occurrence to re-read, and where.

    Returns:
        The facts, or ``still_valid=False`` when it was answered, cancelled,
        deleted, or moved out of the time when raising it helps.

    Raises:
        CalendarUnreadable: The calendar could not be read: said, never a cancel.
    """
    event_id = str(payload.get("event_id") or source_ref)
    event = await reread_event(user, event_id, payload)
    if event is None or not _waits_for_answer(event):
        return MomentFacts(still_valid=False)
    user_tz = resolve_user_timezone(user)
    start = start_of(event, user_tz)
    if start is None:
        return MomentFacts(still_valid=False)
    now = _now()
    due_at, not_after = _window_of(start)
    if not due_at <= now < not_after:
        # Moved later, it is filed again at its new instant; sooner, the
        # hour-before calendar alert has it.
        return MomentFacts(still_valid=False)
    return MomentFacts(
        still_valid=True,
        lines=_fact_lines(event, start, now=now, user_tz=user_tz),
    )
