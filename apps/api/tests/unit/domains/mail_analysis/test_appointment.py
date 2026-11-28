"""What an appointment a mail gives runs into (``mail_analysis.appointment``).

COMPUTED, never a model's word: told to compare times, two families wrote that a 10 o'clock
meeting collided with a 2 pm one, another that an interview moved onto a weekly meeting
collided with nothing (the bench, 2026-11-23). What must hold: spans are half-open (an event
ending at the new start is not in its way); a day-long event is never in the way; the event a
mail MOVES lends its length and is never in its own way, and only one event starting at the
earlier time is that event; and a collision is said only of a change to the calendar a brief
proposes, never of an event it deletes.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from src.domains.mail_analysis.appointment import collisions, moved_event, overlapping
from src.domains.mail_analysis.proposals import Proposal
from src.domains.mail_analysis.records import Record, numbered
from src.domains.mail_analysis.vocabulary import MailProposal

pytestmark = pytest.mark.unit


def _event(target: str, start: tuple[int, int], end: tuple[int, int], day: int = 26) -> Record:
    return Record(
        kind="event",
        when="",
        title=target,
        start=datetime(2026, 11, day, *start),
        end=datetime(2026, 11, day, *end),
        target=target,
    )


BUDGET = _event("budget", (14, 0), (15, 0))
DENTIST = _event("dentist", (16, 0), (16, 45))
HOLIDAY = Record(kind="event", when="2026-11-26, all day", title="Congés", target="holiday")
RECORDS = numbered([BUDGET, DENTIST, HOLIDAY])


def _titles(records: tuple[Record, ...]) -> list[str]:
    return [record.title for record in records]


class TestWhatATimeRunsInto:
    def test_an_hour_from_its_start_unless_an_event_says_otherwise(self) -> None:
        assert _titles(overlapping(datetime(2026, 11, 26, 14, 30), RECORDS)) == ["budget"]
        # Half-open: the budget ends at three, the dentist starts at four.
        assert overlapping(datetime(2026, 11, 26, 15, 0), RECORDS) == ()
        assert overlapping(None, RECORDS) == ()

    def test_a_day_long_event_is_never_in_the_way(self) -> None:
        assert "Congés" not in _titles(overlapping(datetime(2026, 11, 26, 9, 0), RECORDS))

    def test_the_event_moved_lends_its_length_and_is_never_in_its_own_way(self) -> None:
        was = datetime(2026, 11, 26, 14, 0)
        assert moved_event(RECORDS, was) is not None
        moved_onto_the_dentist = overlapping(datetime(2026, 11, 26, 15, 30), RECORDS, was=was)
        assert _titles(moved_onto_the_dentist) == ["dentist"]

    def test_only_one_event_starting_then_is_the_one_moved(self) -> None:
        twin = numbered([BUDGET, _event("standup", (14, 0), (14, 15)), DENTIST])
        assert moved_event(twin, datetime(2026, 11, 26, 14, 0)) is None
        # A day alone names no time: no event is told apart by it.
        assert moved_event(RECORDS, date(2026, 11, 26)) is None


class TestACollision:
    def test_said_only_of_a_change_to_the_calendar(self) -> None:
        start = datetime(2026, 11, 26, 14, 30)
        assert _titles(collisions([Proposal(MailProposal.EVENT_CREATE)], start, RECORDS)) == [
            "budget"
        ]
        assert collisions([Proposal(MailProposal.REPLY)], start, RECORDS) == ()

    def test_an_event_deleted_is_not_in_the_way(self) -> None:
        start = datetime(2026, 11, 26, 14, 30)
        budget = RECORDS[0]
        proposals = [
            Proposal(MailProposal.EVENT_CREATE),
            Proposal(MailProposal.EVENT_DELETE, budget),
        ]
        assert collisions(proposals, start, RECORDS) == ()

    def test_an_update_moves_its_own_event(self) -> None:
        dentist = RECORDS[1]
        moved = collisions(
            [Proposal(MailProposal.EVENT_UPDATE, dentist)], datetime(2026, 11, 26, 14, 15), RECORDS
        )
        # The dentist lasts 45 minutes: moved to 14:15 it runs into the budget, not into itself.
        assert _titles(moved) == ["budget"]
