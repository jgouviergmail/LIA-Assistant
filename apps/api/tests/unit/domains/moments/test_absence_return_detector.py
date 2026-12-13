"""« Welcome back » — the first morning after a period away, found and re-checked.

A period away is something on the calendar that covers several days: a holiday,
a trip, a leave. The day it ends nobody tells the person what piled up while
they were gone, and a pass reading the coming events cannot see a period that
is over. What is pinned:

- **a period, not an event**: it covers at least ``moments_absence_min_days``
  calendar days, and a timed one lasts a whole day at least (a night shift spans
  two dates and is no absence).
- **its instant is the first day back**: the person's local midnight after it,
  worth saying until ``moments_absence_return_window_hours`` into that day.
- **filed on its last day, seen while under way**: the pass reads four hours
  back, so a period is filed before it ends, whatever the person's active hours.
- **declined or cancelled is no absence**, and a period extended meanwhile waits
  for its new end.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import MOMENTS_ABSENCE_FILING_HORIZON_HOURS
from src.core.exceptions import ConnectorAPIError
from src.domains.moments.detection import CalendarUnreadable, DetectionPass
from src.domains.moments.detectors import absence_return
from src.domains.moments.models import MomentKind
from src.domains.shared.consultation_surfaces import SourceNotOpened
from tests.helpers.moment_calendars import calendar_opener, event_reader, unavailable_calendar

pytestmark = pytest.mark.unit

_DETECTION = "src.domains.moments.detection"
_MODULE = "src.domains.moments.detectors.absence_return"
#: Sunday 7 December 2026, 18:00 in Paris: the last evening of a week away.
NOW = datetime(2026, 12, 7, 17, 0, tzinfo=UTC)
PARIS = "Europe/Paris"
ME = "moi@example.com"


def _user(zone: str = PARIS) -> Any:
    return SimpleNamespace(id=uuid4(), email=ME, timezone=zone)


def _away(
    first: str = "2026-12-01", back: str = "2026-12-08", key: str = "away-1", **overrides: Any
) -> dict[str, Any]:
    """An all-day period: ``back`` is the provider's exclusive end, the first day back."""
    event: dict[str, Any] = {
        "id": key,
        "summary": "Vacances en Bretagne",
        "status": "confirmed",
        "start": {"date": first},
        "end": {"date": back},
    }
    event.update(overrides)
    return event


def _trip(start: datetime, end: datetime, **overrides: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "id": "trip-1",
        "summary": "Salon à Lyon",
        "status": "confirmed",
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
    }
    event.update(overrides)
    return event


def _paris_midnight(day: str) -> datetime:
    from zoneinfo import ZoneInfo

    return datetime.combine(date.fromisoformat(day), datetime.min.time(), tzinfo=ZoneInfo(PARIS))


async def _detect(
    items: list[dict[str, Any]], *, now: datetime = NOW, opener: Any = None
) -> list[Any]:
    with patch(f"{_DETECTION}.open_active_calendar", new=opener or calendar_opener(items)):
        return await absence_return.detect(DetectionPass(_user(), now))


class TestWhatIsFiled:
    async def test_a_week_away_ending_tonight_is_filed_for_the_first_morning_back(
        self,
    ) -> None:
        [candidate] = await _detect([_away()])

        first_back = _paris_midnight("2026-12-08")
        assert candidate.kind == MomentKind.ABSENCE_RETURN.value
        assert candidate.source_ref == "away-1"
        assert candidate.due_at == first_back
        assert candidate.not_after == first_back + timedelta(
            hours=settings.moments_absence_return_window_hours
        )
        assert candidate.payload == {
            "title": "Vacances en Bretagne",
            "first_day": "2026-12-01",
            "first_back": "2026-12-08",
        }

    async def test_a_trip_of_three_dates_counts_as_a_period_away(self) -> None:
        """Friday 18:00 to Sunday 20:00: back the Monday, its midnight the instant."""
        start = _paris_midnight("2026-12-04") + timedelta(hours=18)
        end = _paris_midnight("2026-12-06") + timedelta(hours=20)
        now = _paris_midnight("2026-12-06") + timedelta(hours=10)

        [candidate] = await _detect([_trip(start, end)], now=now)

        assert candidate.due_at == _paris_midnight("2026-12-07")
        assert candidate.payload["first_back"] == "2026-12-07"

    async def test_a_period_ending_at_midnight_is_back_that_very_day(self) -> None:
        start = _paris_midnight("2026-12-05")
        end = _paris_midnight("2026-12-08")

        [candidate] = await _detect([_trip(start, end)])

        assert candidate.due_at == _paris_midnight("2026-12-08")

    async def test_a_period_over_but_still_worth_saying_is_filed_due_at_once(self) -> None:
        """A period ended a few hours ago, read back by the pass: filed, already due."""
        start = _paris_midnight("2026-12-04") + timedelta(hours=9)
        end = _paris_midnight("2026-12-06") + timedelta(hours=22)
        now = _paris_midnight("2026-12-07") + timedelta(hours=1)

        [candidate] = await _detect([_trip(start, end)], now=now)

        assert candidate.due_at == _paris_midnight("2026-12-07") <= now


class TestWhatIsNoPeriodAway:
    async def test_a_single_day_files_nothing(self) -> None:
        assert await _detect([_away(first="2026-12-07", back="2026-12-08")]) == []

    async def test_an_overnight_shift_spans_two_dates_and_files_nothing(self) -> None:
        start = _paris_midnight("2026-12-07") + timedelta(hours=22)
        end = _paris_midnight("2026-12-08") + timedelta(hours=6)

        assert await _detect([_trip(start, end)]) == []

    async def test_a_period_that_repeats_is_a_routine_never_an_absence(self) -> None:
        """A weekly custody or on-call period would be welcomed back every week."""
        weekly = _away(key="custody_20261201", recurringEventId="custody")

        assert await _detect([weekly]) == []

    async def test_a_cancelled_period_files_nothing(self) -> None:
        assert await _detect([_away(status="cancelled")]) == []

    async def test_a_period_the_person_declined_files_nothing(self) -> None:
        declined = _away(attendees=[{"email": ME, "self": True, "responseStatus": "declined"}])

        assert await _detect([declined]) == []


class TestFiledOnItsLastDay:
    async def test_a_period_ending_beyond_the_horizon_is_filed_later(self) -> None:
        far = NOW + timedelta(hours=MOMENTS_ABSENCE_FILING_HORIZON_HOURS + 30)

        assert await _detect([_away(back=f"{far:%Y-%m-%d}")]) == []

    async def test_a_period_whose_welcome_has_passed_files_nothing(self) -> None:
        late = _paris_midnight("2026-12-08") + timedelta(
            hours=settings.moments_absence_return_window_hours, minutes=5
        )

        assert await _detect([_away()], now=late) == []


class TestWhatCannotBeRead:
    async def test_no_calendar_connected_opens_nothing(self) -> None:
        with pytest.raises(SourceNotOpened):
            await _detect([], opener=unavailable_calendar())

    async def test_a_calendar_that_failed_is_said(self) -> None:
        with pytest.raises(CalendarUnreadable):
            await _detect([], opener=calendar_opener(RuntimeError("calendar down")))


class TestRevalidation:
    PAYLOAD = {
        "title": "Vacances en Bretagne",
        "first_day": "2026-12-01",
        "first_back": "2026-12-08",
    }
    MORNING = _paris_midnight("2026-12-08") + timedelta(hours=9)

    async def _revalidate(self, event: Any) -> Any:
        with (
            patch(f"{_DETECTION}.open_active_calendar", new=event_reader(event)),
            patch(f"{_MODULE}._now", return_value=self.MORNING),
        ):
            return await absence_return.revalidate(_user(), "away-1", self.PAYLOAD)

    async def test_the_first_morning_back_is_said_with_the_period(self) -> None:
        facts = await self._revalidate(_away())

        assert facts.still_valid is True
        assert facts.lines == (
            'Away: "Vacances en Bretagne"',
            "From 2026-12-01 to 2026-12-07 (7 days)",
            "First day back: 2026-12-08 (today)",
        )

    async def test_a_period_extended_meanwhile_waits_for_its_new_end(self) -> None:
        assert (await self._revalidate(_away(back="2026-12-10"))).still_valid is False

    async def test_a_period_cancelled_meanwhile_is_never_said(self) -> None:
        assert (await self._revalidate(_away(status="cancelled"))).still_valid is False

    async def test_a_period_shortened_below_an_absence_is_never_said(self) -> None:
        assert (
            await self._revalidate(_away(first="2026-12-07", back="2026-12-08"))
        ).still_valid is False

    async def test_a_deleted_period_leaves_nothing_to_say(self) -> None:
        gone = ConnectorAPIError("google_calendar", 410, "Gone")

        assert (await self._revalidate(gone)).still_valid is False

    async def test_a_re_read_that_failed_is_said(self) -> None:
        with pytest.raises(CalendarUnreadable):
            await self._revalidate(ConnectorAPIError("google_calendar", 500, "Backend Error"))
