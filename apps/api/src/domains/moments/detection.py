"""One account's detection pass: what every detector reads, read once.

The sweep runs every kind's detector for one account every few minutes, and
three kinds read the same thing: the calendars the account owns. Each used to
open the calendar for itself, which made three kinds three reads of one window
per pass (ADR-414: one trigger reads a thing once). The pass holds that read for
the kinds that ask, in the order the sweep runs them.

Two answers are not data, and are said rather than returned as an empty
calendar (« unreadable is not empty », ADR-263):

- no calendar is connected: ``SourceNotOpened``, so the register files nothing
  for a source LIA never opened;
- the calendar could not be read (an expired connection, a provider failure):
  ``CalendarUnreadable``, filed as a failed consultation, and never asked again
  by the next kind of the same pass.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Final
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog

from src.core.config import get_settings
from src.core.constants import CALENDAR_WINDOW_READ_MAX
from src.core.time_utils import resolve_user_timezone
from src.domains.connectors.calendar_access import (
    CalendarAccess,
    CalendarUnavailable,
    open_active_calendar,
)
from src.domains.connectors.clients.calendar_lists import (
    calendar_ref,
    event_key,
    owned_calendar_by_ref,
    read_owned_events,
)
from src.domains.moments.calendar_reading import event_instant
from src.domains.shared.consultation_surfaces import SourceNotOpened

logger = structlog.get_logger(__name__)

#: What every calendar kind asks the provider for, where it projects fields
#: (Graph and CalDAV answer whole events). ``attendees`` and ``organizer`` carry
#: the scores and the person's own answer, ``status`` says a cancellation, and
#: ``recurringEventId`` names the series an occurrence belongs to.
CALENDAR_EVENT_FIELDS: Final[list[str]] = [
    "id",
    "summary",
    "start",
    "end",
    "location",
    "attendees",
    "organizer",
    "status",
    "hangoutLink",
    "recurringEventId",
]


#: The register's name for the pass's one calendar read (the ``moment`` surface).
CALENDAR_SECTION: Final = "calendar"


class CalendarUnreadable(Exception):
    """The calendar could not be read this pass: never « nothing on it »."""


@dataclass(frozen=True, slots=True)
class CalendarWindow:
    """The events of every calendar the account owns, over the pass's window.

    Attributes:
        events: Each event once, the default calendar's first.
        calendar_of: The calendar each event id was read in.
        default_read: The default calendar, under the id it was READ by.
        start: The window's first instant.
        end: The window's last instant.
    """

    events: tuple[Mapping[str, Any], ...]
    calendar_of: Mapping[str, str]
    default_read: str
    start: datetime
    end: datetime

    def next_end(self, after: datetime, user_tz: ZoneInfo) -> datetime | None:
        """The first instant after ``after`` at which one of these timed events ends.

        A follow-up is filed once its event has ended: the sweep reads the calendar again
        then, rather than at its next fixed read (``moments/cadence``). An all-day event
        earns no follow-up, and names no end here.

        Args:
            after: The instant the pass ran at.
            user_tz: The zone a naive local time is read in.

        Returns:
            The earliest end ahead, or None when no event of the window ends after it.
        """
        ends = (event_instant(event.get("end"), user_tz) for event in self.events)
        return min((end for end in ends if end is not None and end > after), default=None)

    def calendar_ref_of(self, event: Mapping[str, Any]) -> str | None:
        """What a filed moment keeps of the calendar an event was read in.

        Nothing for the default one; a DIGEST for any other, never its id, which
        Google spells as its owner's address.

        Args:
            event: An event of this window.

        Returns:
            The digest, or None for the default calendar.
        """
        calendar_id = self.calendar_of.get(event_key(event))
        if calendar_id is None or calendar_id == self.default_read:
            return None
        return calendar_ref(calendar_id)


def window_bounds(now: datetime) -> tuple[datetime, datetime]:
    """The span one pass reads: every calendar kind's need, in one window.

    Back far enough for a meeting that ended (``moments_detect_lookback_minutes``),
    ahead far enough for the meeting that may chain after it and for an
    invitation that starts soon. A period away is read while it is under way, so
    it adds nothing to either side.

    Args:
        now: The instant the pass runs at.

    Returns:
        The window's first and last instants.
    """
    settings = get_settings()
    ahead = max(
        timedelta(minutes=settings.moments_event_chain_gap_minutes),
        timedelta(hours=settings.moments_invitation_lead_hours),
    )
    return now - timedelta(minutes=settings.moments_detect_lookback_minutes), now + ahead


class _Read(Enum):
    """Where the pass's one calendar read stands."""

    NOT_YET = "not_yet"
    DONE = "done"
    NONE_CONNECTED = "none_connected"
    FAILED = "failed"


class DetectionPass:
    """What one account's detectors read during one pass, each source at most once.

    The sweep awaits its detectors one after the other, so the memo needs no
    lock: a second kind asking finds the first kind's answer, read or refusal.

    Attributes:
        user: The account row (id, timezone, email).
        now: The instant the pass runs at.
    """

    def __init__(self, user: Any, now: datetime) -> None:
        """Start a pass that has read nothing yet.

        Args:
            user: The account row.
            now: The instant the pass runs at.
        """
        self.user = user
        self.now = now
        self._state = _Read.NOT_YET
        self._window: CalendarWindow | None = None

    @property
    def opened(self) -> tuple[str, ...]:
        """The sources this pass opened: what the register files, once each."""
        return (CALENDAR_SECTION,) if self._state in {_Read.DONE, _Read.FAILED} else ()

    @property
    def failed(self) -> tuple[str, ...]:
        """The sources this pass opened and could not read."""
        return (CALENDAR_SECTION,) if self._state is _Read.FAILED else ()

    def next_end(self) -> datetime | None:
        """When an event this pass read ends next; None when it read no calendar."""
        if self._window is None:
            return None
        return self._window.next_end(self.now, resolve_user_timezone(self.user))

    async def calendar(self) -> CalendarWindow:
        """Every event of the account's own calendars over the pass's window.

        Returns:
            The window, read once for the whole pass.

        Raises:
            SourceNotOpened: The account has no calendar connected.
            CalendarUnreadable: The calendar could not be read this pass.
        """
        if self._state is _Read.NOT_YET:
            await self._read_calendar()
        if self._state is _Read.NONE_CONNECTED:
            raise SourceNotOpened("calendar")
        if self._window is None:
            raise CalendarUnreadable("calendar")
        return self._window

    async def _read_calendar(self) -> None:
        """Read the window once and remember the outcome, whichever it is."""
        user_id = UUID(str(self.user.id))
        start, end = window_bounds(self.now)
        try:
            async with open_active_calendar(user_id) as access:
                if not isinstance(access, CalendarAccess):
                    # The briefing's two sentences: an expired connection is not
                    # an absent one (« connect a calendar » / « reconnect it »).
                    self._state = (
                        _Read.NONE_CONNECTED
                        if access is CalendarUnavailable.NO_CONNECTOR
                        else _Read.FAILED
                    )
                    return
                default_id = access.calendar_id
                owned = await read_owned_events(
                    access.client,
                    default_id,
                    [(start.isoformat(), end.isoformat())],
                    bound=CALENDAR_WINDOW_READ_MAX,
                    fields=CALENDAR_EVENT_FIELDS,
                )
        except Exception as exc:  # noqa: BLE001 - said as a failed read, never raised raw
            logger.warning(
                "moment_calendar_read_failed",
                user_id=str(user_id),
                error_type=type(exc).__name__,
            )
            self._state = _Read.FAILED
            return
        self._window = CalendarWindow(
            events=tuple(event for event in owned.events if isinstance(event, Mapping)),
            calendar_of=dict(owned.calendar_of),
            # The default as it was READ: ``primary`` is read under the main id.
            default_read=owned.calendars[0] if owned.calendars else default_id,
            start=start,
            end=end,
        )
        self._state = _Read.DONE


#: Where a filed payload keeps the digest of a calendar other than the default.
CALENDAR_REF_KEY: Final = "calendar_ref"

#: What a provider answers for an event that no longer exists.
_GONE_STATUSES: Final = frozenset({404, 410})


def _is_gone(exc: BaseException) -> bool:
    """Whether a failure says the event no longer exists, read from its status.

    Structural, never from the message (ADR-303): the status of the exception or
    of anything in its cause chain.
    """
    seen: BaseException | None = exc
    while seen is not None:
        if getattr(seen, "status_code", None) in _GONE_STATUSES:
            return True
        seen = seen.__cause__
    return False


async def _calendar_to_reread(access: CalendarAccess, payload: Mapping[str, Any]) -> str | None:
    """The calendar a moment's event was read in, or None when it is no longer theirs.

    A payload that names none came from the default calendar (and every moment
    filed before every calendar was read did): it is re-read there, unlisted.
    """
    ref = payload.get(CALENDAR_REF_KEY)
    if not ref:
        return str(access.calendar_id)
    return await owned_calendar_by_ref(access.client, access.calendar_id, str(ref))


async def reread_event(
    user: Any, event_id: str, payload: Mapping[str, Any]
) -> Mapping[str, Any] | None:
    """The event a moment is about, as it stands now.

    A moment is detected minutes to hours before it is served, and the world
    moves; every revalidation re-reads its event through this one door, so « the
    fact is gone » and « the fact could not be read » stay two answers.

    Args:
        user: The account row.
        event_id: The provider id of the event (an occurrence, for a series).
        payload: What the detector filed: where to re-read it.

    Returns:
        The event, or None when there is no longer a fact to speak of: no
        calendar connected, a calendar no longer theirs, an event deleted.

    Raises:
        CalendarUnreadable: The calendar could not be read: never « gone ».
    """
    user_id = UUID(str(user.id))
    try:
        async with open_active_calendar(user_id) as access:
            if not isinstance(access, CalendarAccess):
                if access is CalendarUnavailable.NO_CONNECTOR:
                    return None
                raise CalendarUnreadable("calendar")
            calendar_id = await _calendar_to_reread(access, payload)
            if calendar_id is None:
                return None
            event = await access.client.get_event(
                event_id=event_id,
                calendar_id=calendar_id,
                fields=CALENDAR_EVENT_FIELDS,
            )
    except CalendarUnreadable:
        raise
    except Exception as exc:
        if _is_gone(exc):
            return None
        logger.info(
            "moment_revalidation_unreadable",
            user_id=str(user_id),
            error_type=type(exc).__name__,
        )
        raise CalendarUnreadable("calendar") from exc
    return event if isinstance(event, Mapping) and event else None


__all__ = [
    "CALENDAR_EVENT_FIELDS",
    "CALENDAR_SECTION",
    "CALENDAR_REF_KEY",
    "CalendarUnreadable",
    "CalendarWindow",
    "DetectionPass",
    "reread_event",
    "window_bounds",
]
