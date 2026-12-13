"""« An invitation you have not answered starts soon » — found, then re-checked before it is said.

What the detector must refuse matters as much as what it files:

- **only an invitation still waiting for the person's answer**, on every provider:
  Google and iCloud mark the person's attendee, Graph states their answer, and
  an event they organise has no invitation to answer.
- **only while answering still helps**: from the lead before its start until the
  notice under which the hour-before calendar alert has it.
- **one series, one question**: an unanswered recurring invitation is raised once,
  not at each occurrence.
- **its instant is the event's, not the pass's**: a moment due at « now » would be
  a new instant at every pass, and a cancelled one would be armed again forever.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.exceptions import ConnectorAPIError
from src.domains.moments.detection import CalendarUnreadable, DetectionPass
from src.domains.moments.detectors import invitation_pending
from src.domains.moments.models import MomentKind
from src.domains.shared.consultation_surfaces import SourceNotOpened
from tests.helpers.moment_calendars import (
    MAIN_CALENDAR,
    calendar_opener,
    event_reader,
    unavailable_calendar,
)

pytestmark = pytest.mark.unit

_DETECTION = "src.domains.moments.detection"
_MODULE = "src.domains.moments.detectors.invitation_pending"
NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
ME = "moi@example.com"


def _user(zone: str = "UTC") -> Any:
    return SimpleNamespace(id=uuid4(), email=ME, timezone=zone)


def _invitation(
    *,
    starts_in: timedelta = timedelta(hours=6),
    answer: str = "needsAction",
    key: str = "inv-1",
    **overrides: Any,
) -> dict[str, Any]:
    """An invitation Marc sent the person, as Google normalises it."""
    start = NOW + starts_in
    event: dict[str, Any] = {
        "id": key,
        "summary": "Revue budget",
        "status": "confirmed",
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": (start + timedelta(hours=1)).isoformat()},
        "organizer": {"email": "marc@example.com", "displayName": "Marc Dupont"},
        "attendees": [
            {"email": ME, "self": True, "responseStatus": answer},
            {"email": "marc@example.com", "displayName": "Marc Dupont"},
            {"email": "julie@example.com", "displayName": "Julie Martin"},
        ],
    }
    event.update(overrides)
    return event


async def _detect(items: list[dict[str, Any]], *, user: Any = None, opener: Any = None) -> Any:
    with patch(f"{_DETECTION}.open_active_calendar", new=opener or calendar_opener(items)):
        return await invitation_pending.detect(DetectionPass(user or _user(), NOW))


class TestWhatIsFiled:
    async def test_an_unanswered_invitation_starting_soon_is_filed(self) -> None:
        [candidate] = await _detect([_invitation()])

        start = NOW + timedelta(hours=6)
        assert candidate.kind == MomentKind.INVITATION_PENDING.value
        assert candidate.source_ref == "inv-1"
        assert candidate.due_at == start - timedelta(hours=settings.moments_invitation_lead_hours)
        assert candidate.not_after == start - timedelta(
            minutes=settings.moments_invitation_min_notice_minutes
        )

    async def test_the_payload_names_the_event_and_no_one_in_it(self) -> None:
        [candidate] = await _detect([_invitation()])

        assert candidate.payload == {
            "event_id": "inv-1",
            "title": "Revue budget",
            "start": (NOW + timedelta(hours=6)).isoformat(),
        }

    async def test_an_invitation_in_another_calendar_keeps_a_digest_of_it(self) -> None:
        from src.domains.connectors.clients.calendar_lists import calendar_ref

        other = "team@group.calendar.google.com"
        opener = calendar_opener(
            [], default=MAIN_CALENDAR, held={MAIN_CALENDAR: [], other: [_invitation()]}
        )
        [candidate] = await _detect([], opener=opener)

        assert candidate.payload["calendar_ref"] == calendar_ref(other)

    async def test_graph_states_the_answer_instead_of_marking_the_person(self) -> None:
        graph = _invitation(myResponse="needsAction")
        graph["attendees"] = [{"email": "marc@example.com"}, {"email": "julie@example.com"}]

        assert len(await _detect([graph])) == 1

    async def test_an_all_day_invitation_starts_at_the_persons_midnight(self) -> None:
        paris = "Europe/Paris"
        all_day = _invitation(start={"date": "2026-12-13"}, end={"date": "2026-12-14"})
        [candidate] = await _detect([all_day], user=_user(paris))

        midnight = datetime(2026, 12, 12, 23, 0, tzinfo=UTC)  # 13 December, 00:00 in Paris
        assert candidate.payload["start"] == midnight.isoformat()
        assert candidate.due_at == midnight - timedelta(
            hours=settings.moments_invitation_lead_hours
        )


class TestWhatIsNotAnInvitationToAnswer:
    @pytest.mark.parametrize("answer", ["accepted", "declined", "tentative"])
    async def test_an_answered_invitation_files_nothing(self, answer: str) -> None:
        assert await _detect([_invitation(answer=answer)]) == []

    async def test_an_event_the_person_organises_files_nothing(self) -> None:
        mine = _invitation(organizer={"email": ME, "self": True})

        assert await _detect([mine]) == []

    async def test_an_event_that_invites_someone_else_files_nothing(self) -> None:
        theirs = _invitation()
        theirs["attendees"] = [{"email": "marc@example.com", "responseStatus": "needsAction"}]

        assert await _detect([theirs]) == []

    async def test_a_cancelled_invitation_files_nothing(self) -> None:
        assert await _detect([_invitation(status="cancelled")]) == []


class TestOnlyWhileAnsweringHelps:
    async def test_an_invitation_beyond_the_lead_waits(self) -> None:
        later = timedelta(hours=settings.moments_invitation_lead_hours, minutes=30)

        assert await _detect([_invitation(starts_in=later)]) == []

    async def test_an_invitation_inside_the_notice_is_left_to_the_calendar_alert(self) -> None:
        close = timedelta(minutes=settings.moments_invitation_min_notice_minutes - 5)

        assert await _detect([_invitation(starts_in=close)]) == []

    async def test_an_invitation_already_started_files_nothing(self) -> None:
        assert await _detect([_invitation(starts_in=timedelta(minutes=-10))]) == []

    async def test_its_instant_is_the_events_whatever_the_pass(self) -> None:
        """Two passes five minutes apart propose ONE instant: nothing re-arms a closed one."""
        with patch(f"{_DETECTION}.open_active_calendar", new=calendar_opener([_invitation()])):
            [first] = await invitation_pending.detect(DetectionPass(_user(), NOW))
            [second] = await invitation_pending.detect(
                DetectionPass(_user(), NOW + timedelta(minutes=5))
            )

        assert first.due_at == second.due_at


class TestOneSeriesOneQuestion:
    async def test_occurrences_of_a_series_share_one_identity(self) -> None:
        first = _invitation(key="series-1_20261212", recurringEventId="series-1")
        second = _invitation(
            key="series-1_20261213",
            recurringEventId="series-1",
            starts_in=timedelta(hours=20),
        )

        candidates = await _detect([first, second])

        assert {candidate.source_ref for candidate in candidates} == {"series:series-1"}
        # Each names the occurrence to re-read; the repository keeps the first.
        assert candidates[0].payload["event_id"] == "series-1_20261212"


class TestWhatCannotBeRead:
    async def test_no_calendar_connected_opens_nothing(self) -> None:
        with pytest.raises(SourceNotOpened):
            await _detect([], opener=unavailable_calendar())

    async def test_a_calendar_that_failed_is_said(self) -> None:
        with pytest.raises(CalendarUnreadable):
            await _detect([], opener=calendar_opener(RuntimeError("calendar down")))


class TestRevalidation:
    PAYLOAD = {"event_id": "inv-1", "title": "Revue budget"}

    async def _revalidate(self, event: Any, *, user: Any = None) -> Any:
        with (
            patch(f"{_DETECTION}.open_active_calendar", new=event_reader(event)),
            patch(f"{_MODULE}._now", return_value=NOW),
        ):
            return await invitation_pending.revalidate(user or _user(), "inv-1", self.PAYLOAD)

    async def test_an_invitation_still_waiting_is_said_with_its_facts(self) -> None:
        facts = await self._revalidate(
            _invitation(location="Salle Rivoli", starts_in=timedelta(hours=18))
        )

        assert facts.still_valid is True
        assert facts.lines == (
            'Invitation: "Revue budget"',
            "Starts: 2026-12-13 03:00 (their local time), in about 18 hours",
            "Invited by: Marc",
            "Where: Salle Rivoli",
        )

    async def test_an_all_day_invitation_says_its_day(self) -> None:
        all_day = _invitation(start={"date": "2026-12-13"}, end={"date": "2026-12-14"})
        facts = await self._revalidate(all_day)

        assert facts.lines[1] == "Starts: 2026-12-13, all day (their local time), in about 15 hours"

    async def test_a_series_is_re_read_at_the_occurrence_it_named(self) -> None:
        opener = event_reader(_invitation(key="series-1_20261212"))
        with (
            patch(f"{_DETECTION}.open_active_calendar", new=opener),
            patch(f"{_MODULE}._now", return_value=NOW),
        ):
            facts = await invitation_pending.revalidate(
                _user(), "series:series-1", {"event_id": "series-1_20261212"}
            )

        assert facts.still_valid is True

    @pytest.mark.parametrize("answer", ["accepted", "declined", "tentative"])
    async def test_an_invitation_answered_meanwhile_is_never_raised(self, answer: str) -> None:
        assert (await self._revalidate(_invitation(answer=answer))).still_valid is False

    async def test_a_cancelled_invitation_is_never_raised(self) -> None:
        assert (await self._revalidate(_invitation(status="cancelled"))).still_valid is False

    async def test_an_invitation_moved_beyond_the_lead_waits_for_its_new_instant(self) -> None:
        later = timedelta(hours=settings.moments_invitation_lead_hours + 6)

        assert (await self._revalidate(_invitation(starts_in=later))).still_valid is False

    async def test_an_invitation_now_inside_the_notice_is_left_to_the_alert(self) -> None:
        close = timedelta(minutes=settings.moments_invitation_min_notice_minutes - 1)

        assert (await self._revalidate(_invitation(starts_in=close))).still_valid is False

    async def test_a_deleted_invitation_leaves_nothing_to_say(self) -> None:
        gone = ConnectorAPIError("google_calendar", 404, "Not Found")

        assert (await self._revalidate(gone)).still_valid is False

    async def test_a_re_read_that_failed_is_said_never_read_as_an_answer(self) -> None:
        with pytest.raises(CalendarUnreadable):
            await self._revalidate(ConnectorAPIError("google_calendar", 503, "Backend Error"))
