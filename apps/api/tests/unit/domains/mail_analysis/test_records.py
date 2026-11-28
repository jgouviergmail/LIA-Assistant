"""The reader's records a brief reads (``mail_analysis.records``).

What must hold: an event's time is read on the READER's wall, whatever zone the provider wrote
it in (a zone away from UTC, Graph's offset-less shape included); a day-long event is a day,
never a time something runs into; a record names people by name, never by an address, the
reader apart; a task says its due day or that it has none; a reminder says its time; and the
references a model answers with are numbered per kind, in the order read.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import MAIL_ANALYSIS_RECORD_TITLE_MAX_CHARS
from src.core.field_names import FIELD_TASK_LIST_ID
from src.domains.mail_analysis.records import (
    event_record,
    numbered,
    reminder_record,
    task_record,
)

pytestmark = pytest.mark.unit

TOKYO = ZoneInfo("Asia/Tokyo")  # nine hours ahead of UTC: a wrong zone shows at once


def _event(start: dict[str, str], end: dict[str, str], **extra: object) -> dict[str, object]:
    return {"id": "evt-1", "summary": "Réunion budget", "start": start, "end": end, **extra}


class TestAnEvent:
    def test_its_time_is_read_on_the_reader_s_wall(self) -> None:
        record = event_record(
            _event(
                {"dateTime": "2026-11-26T13:00:00Z"},
                {"dateTime": "2026-11-26T14:00:00Z"},
                attendees=[
                    {"displayName": "Claire Martin", "email": "claire@atelier.example"},
                    {"email": "unnamed@atelier.example"},
                    {"displayName": "Camille Robert", "email": "me@example.org", "self": True},
                ],
            ),
            TOKYO,
            calendar_id="cal-main",
        )
        assert record is not None
        assert (record.when, record.start, record.end) == (
            "2026-11-26 22:00–23:00",
            datetime(2026, 11, 26, 22, 0),
            datetime(2026, 11, 26, 23, 0),
        )
        # People by their name, never an address; the reader is not one of « who ».
        assert record.who == "Claire Martin"
        assert (record.kind, record.target, record.container) == ("event", "evt-1", "cal-main")

    def test_graph_s_offset_less_time_in_its_named_zone(self) -> None:
        record = event_record(
            _event(
                {"dateTime": "2026-11-26T13:00:00.0000000", "timeZone": "UTC"},
                {"dateTime": "2026-11-26T13:30:00.0000000", "timeZone": "UTC"},
            ),
            TOKYO,
        )
        assert record is not None and record.when == "2026-11-26 22:00–22:30"

    def test_an_event_crossing_midnight_names_both_days(self) -> None:
        record = event_record(
            _event({"dateTime": "2026-11-26T14:30:00Z"}, {"dateTime": "2026-11-26T16:00:00Z"}),
            TOKYO,
        )
        assert record is not None and record.when == "2026-11-26 23:30 – 2026-11-27 01:00"

    def test_a_day_long_event_is_a_day_never_a_time_in_the_way(self) -> None:
        record = event_record(_event({"date": "2026-11-27"}, {"date": "2026-11-28"}), TOKYO)
        assert record is not None
        assert (record.start, record.end) == (None, None)
        assert record.when.startswith("2026-11-27") and "all day" in record.when

    def test_an_unreadable_start_is_no_record(self) -> None:
        assert event_record(_event({"dateTime": "soon"}, {"dateTime": "later"}), TOKYO) is None
        assert event_record(_event({}, {}), TOKYO) is None

    def test_a_long_title_is_trimmed(self) -> None:
        long = _event(
            {"dateTime": "2026-11-26T13:00:00Z"},
            {"dateTime": "2026-11-26T14:00:00Z"},
            summary="Comité " * 60,
        )
        record = event_record(long, TOKYO)
        assert record is not None and len(record.title) <= MAIL_ANALYSIS_RECORD_TITLE_MAX_CHARS


class TestATaskAndAReminder:
    def test_a_task_says_its_due_day_or_that_it_has_none(self) -> None:
        due = task_record(
            {
                "id": "t-7",
                "title": "Envoyer les prévisions",
                "due": "2026-11-25T00:00:00.000Z",
                FIELD_TASK_LIST_ID: "list-1",
            },
            TOKYO,
        )
        assert due is not None
        assert (due.when, due.title, due.target, due.container) == (
            "due 2026-11-25",
            "Envoyer les prévisions",
            "t-7",
            "list-1",
        )
        undated = task_record({"id": "t-8", "title": "Ranger"}, TOKYO)
        assert undated is not None and undated.when == "no due date"
        assert task_record({"id": "t-9", "title": "  "}, TOKYO) is None

    def test_a_reminder_says_its_time_on_the_reader_s_wall(self) -> None:
        reminder = uuid4()
        record = reminder_record(
            reminder, "Arroser les plantes", datetime(2026, 11, 24, 9, 0, tzinfo=UTC), TOKYO
        )
        assert (record.when, record.start, record.target) == (
            "2026-11-24 18:00",
            datetime(2026, 11, 24, 18, 0),
            str(reminder),
        )


def test_references_are_numbered_per_kind_in_the_order_read() -> None:
    first = event_record(
        _event({"dateTime": "2026-11-26T13:00:00Z"}, {"dateTime": "2026-11-26T14:00:00Z"}), TOKYO
    )
    second = event_record(_event({"date": "2026-11-27"}, {"date": "2026-11-28"}), TOKYO)
    task = task_record({"id": "t-1", "title": "Préparer"}, TOKYO)
    reminder = reminder_record(uuid4(), "Appeler", datetime(2026, 11, 24, tzinfo=UTC), TOKYO)
    assert first and second and task
    refs = [record.ref for record in numbered([first, task, second, reminder])]
    assert refs == ["E1", "T1", "E2", "R1"]
