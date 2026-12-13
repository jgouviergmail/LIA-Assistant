"""One detection pass reads the person's calendars once, and says what it could not read.

Three kinds of moment read the same calendars at every pass. Each used to open
them for itself, so three kinds would have been three reads of one window per
account every five minutes (ADR-414: one trigger reads a thing once). What is
pinned here:

- **one read, whatever the number of kinds asking.**
- **no calendar is not an empty calendar.** An account with none connected opens
  nothing, and the register must file nothing for it.
- **a read that failed is said.** « Could not look » is never « found nothing »,
  and a failed read is not retried by the next kind of the same pass.
- **the window covers every kind**: back far enough for a meeting that just
  ended, ahead far enough for an invitation that starts soon.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.connectors.calendar_access import CalendarUnavailable
from src.domains.connectors.clients.calendar_lists import calendar_ref
from src.domains.moments.detection import (
    CalendarUnreadable,
    DetectionPass,
    window_bounds,
)
from src.domains.shared.consultation_surfaces import SourceNotOpened
from tests.helpers.moment_calendars import (
    MAIN_CALENDAR,
    calendar_opener,
    owned_calendar_client,
    unavailable_calendar,
)

pytestmark = pytest.mark.unit

_MODULE = "src.domains.moments.detection"
NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def _user() -> Any:
    return SimpleNamespace(id=uuid4(), email="moi@example.com", timezone="UTC")


def _event(key: str) -> dict[str, Any]:
    return {
        "id": key,
        "summary": "Budget",
        "start": {"dateTime": "2026-12-12T08:00:00Z"},
        "end": {"dateTime": "2026-12-12T08:45:00Z"},
    }


class TestOneReadPerPass:
    async def test_every_kind_reads_the_same_window_once(self) -> None:
        client = owned_calendar_client([_event("e1")])
        detection = DetectionPass(_user(), NOW)

        with patch(f"{_MODULE}.open_active_calendar", new=calendar_opener([], client=client)):
            first = await detection.calendar()
            second = await detection.calendar()

        assert first is second
        assert [event["id"] for event in first.events] == ["e1"]
        client.list_calendars.assert_awaited_once()
        client.list_events_window.assert_awaited_once()

    async def test_the_window_asked_covers_every_kind(self) -> None:
        client = owned_calendar_client([])
        with patch(f"{_MODULE}.open_active_calendar", new=calendar_opener([], client=client)):
            await DetectionPass(_user(), NOW).calendar()

        start, end = window_bounds(NOW)
        _, time_min, time_max = client.list_events_window.await_args.args
        assert (time_min, time_max) == (start.isoformat(), end.isoformat())

    def test_the_window_reaches_back_to_an_ended_meeting_and_ahead_to_an_invitation(
        self,
    ) -> None:
        start, end = window_bounds(NOW)

        assert start == NOW - timedelta(minutes=settings.moments_detect_lookback_minutes)
        assert end == NOW + max(
            timedelta(minutes=settings.moments_event_chain_gap_minutes),
            timedelta(hours=settings.moments_invitation_lead_hours),
        )


class TestWhatIsNotACalendar:
    async def test_no_calendar_connected_opens_nothing(self) -> None:
        detection = DetectionPass(_user(), NOW)
        opener = unavailable_calendar(CalendarUnavailable.NO_CONNECTOR)

        with patch(f"{_MODULE}.open_active_calendar", new=opener):
            with pytest.raises(SourceNotOpened):
                await detection.calendar()
            # Asked again by the next kind: still nothing, and nothing opened anew.
            with pytest.raises(SourceNotOpened):
                await detection.calendar()

    @pytest.mark.parametrize(
        "reason", [CalendarUnavailable.NO_CREDENTIALS, CalendarUnavailable.NO_CLIENT]
    )
    async def test_a_calendar_that_cannot_be_opened_is_a_failed_read(
        self, reason: CalendarUnavailable
    ) -> None:
        """An expired connection is the briefing's « your connection expired »: not empty."""
        with patch(f"{_MODULE}.open_active_calendar", new=unavailable_calendar(reason)):
            with pytest.raises(CalendarUnreadable):
                await DetectionPass(_user(), NOW).calendar()

    async def test_a_provider_failure_is_said_and_never_retried_within_the_pass(self) -> None:
        client = owned_calendar_client(RuntimeError("calendar down"))
        detection = DetectionPass(_user(), NOW)

        with patch(f"{_MODULE}.open_active_calendar", new=calendar_opener([], client=client)):
            with pytest.raises(CalendarUnreadable):
                await detection.calendar()
            with pytest.raises(CalendarUnreadable):
                await detection.calendar()

        client.list_events_window.assert_awaited_once()


class TestWhereAnEventWasRead:
    async def test_an_event_of_the_default_calendar_names_none(self) -> None:
        opener = calendar_opener([_event("e1")], default=MAIN_CALENDAR)
        with patch(f"{_MODULE}.open_active_calendar", new=opener):
            window = await DetectionPass(_user(), NOW).calendar()

        assert window.calendar_ref_of(window.events[0]) is None

    async def test_an_event_of_another_calendar_keeps_a_digest_of_it(self) -> None:
        other = "team@group.calendar.google.com"
        opener = calendar_opener(
            [], default=MAIN_CALENDAR, held={MAIN_CALENDAR: [], other: [_event("e2")]}
        )
        with patch(f"{_MODULE}.open_active_calendar", new=opener):
            window = await DetectionPass(_user(), NOW).calendar()

        assert window.calendar_ref_of(window.events[0]) == calendar_ref(other)


class TestReReadingAnEvent:
    """Every revalidation re-reads its event through one door, with two answers that differ."""

    async def test_an_event_still_there_is_read_where_it_was_found(self) -> None:
        from src.domains.moments.detection import reread_event
        from tests.helpers.moment_calendars import event_reader

        opener = event_reader({"id": "e1", "summary": "Budget"})
        with patch(f"{_MODULE}.open_active_calendar", new=opener):
            event = await reread_event(_user(), "e1", {})

        assert event == {"id": "e1", "summary": "Budget"}

    @pytest.mark.parametrize("status", [404, 410])
    async def test_a_deleted_event_is_a_fact_gone(self, status: int) -> None:
        from src.core.exceptions import ConnectorAPIError
        from src.domains.moments.detection import reread_event
        from tests.helpers.moment_calendars import event_reader

        gone = ConnectorAPIError("google_calendar", status, "Not Found")
        with patch(f"{_MODULE}.open_active_calendar", new=event_reader(gone)):
            assert await reread_event(_user(), "e1", {}) is None

    async def test_a_read_that_failed_is_never_a_fact_gone(self) -> None:
        from src.core.exceptions import ConnectorAPIError
        from src.domains.moments.detection import reread_event
        from tests.helpers.moment_calendars import event_reader

        down = ConnectorAPIError("google_calendar", 503, "Backend Error")
        with patch(f"{_MODULE}.open_active_calendar", new=event_reader(down)):
            with pytest.raises(CalendarUnreadable):
                await reread_event(_user(), "e1", {})

    async def test_a_calendar_disconnected_since_leaves_nothing_to_say(self) -> None:
        from src.domains.moments.detection import reread_event

        with patch(f"{_MODULE}.open_active_calendar", new=unavailable_calendar()):
            assert await reread_event(_user(), "e1", {}) is None

    async def test_an_expired_connection_is_a_failed_read(self) -> None:
        from src.domains.moments.detection import reread_event

        opener = unavailable_calendar(CalendarUnavailable.NO_CREDENTIALS)
        with patch(f"{_MODULE}.open_active_calendar", new=opener):
            with pytest.raises(CalendarUnreadable):
                await reread_event(_user(), "e1", {})

    async def test_a_calendar_no_longer_theirs_leaves_nothing_to_say(self) -> None:
        from src.domains.moments.detection import reread_event
        from tests.helpers.moment_calendars import event_reader

        opener = event_reader({"id": "e1"})
        with patch(f"{_MODULE}.open_active_calendar", new=opener):
            event = await reread_event(_user(), "e1", {"calendar_ref": calendar_ref("gone@x")})

        assert event is None


class TestTheNextEnd:
    """When the calendar is read again: right after an event it read ends (2026-12-12).

    A follow-up is filed once its event has ended, so the sweep's slower detection clock
    wakes at the first timed end ahead of the pass, never at an all-day one.
    """

    @staticmethod
    def _ending(key: str, minutes: int) -> dict[str, Any]:
        return {
            "id": key,
            "summary": "Budget",
            "start": {"dateTime": (NOW - timedelta(hours=1)).isoformat()},
            "end": {"dateTime": (NOW + timedelta(minutes=minutes)).isoformat()},
        }

    async def test_the_first_timed_event_to_end_after_the_pass(self) -> None:
        all_day = {"id": "day", "start": {"date": "2026-12-12"}, "end": {"date": "2026-12-13"}}
        events = [self._ending("ended", -5), self._ending("later", 40), self._ending("soon", 10)]
        detection = DetectionPass(_user(), NOW)
        with patch(f"{_MODULE}.open_active_calendar", new=calendar_opener([*events, all_day])):
            await detection.calendar()

        assert detection.next_end() == NOW + timedelta(minutes=10)

    async def test_nothing_read_or_a_failed_read_names_no_end(self) -> None:
        assert DetectionPass(_user(), NOW).next_end() is None
        failed = DetectionPass(_user(), NOW)
        with (
            patch(f"{_MODULE}.open_active_calendar", new=calendar_opener(RuntimeError("down"))),
            pytest.raises(CalendarUnreadable),
        ):
            await failed.calendar()

        assert failed.next_end() is None
