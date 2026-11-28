"""What a brief proposes, and the references it answers with (``mail_analysis.proposals``).

What must hold: a proposal on a record is kept only when that record was LISTED and is of its
kind — a model naming « T9 » or changing a task through « event_update » proposes nothing —,
each proposal once, the most useful first, at most the published number; and no reference
reaches the screen: a bracketed one is taken out, a bare one gives way to its record's title,
whatever script surrounds it, never inside a longer reference. A creation carries the thing the
mail brings that it creates (``items``), named ``I1``… or bound to the first of its kind, so its
gesture opens prefilled.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from src.core.constants import MAIL_ANALYSIS_ACTIONS_MAX
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.proposals import (
    CREATION_OF_NEED,
    Proposal,
    keep_proposals,
    proposals_of_sort,
    without_refs,
)
from src.domains.mail_analysis.records import Record, numbered
from src.domains.mail_analysis.vocabulary import MailNeed, MailProposal

pytestmark = pytest.mark.unit

RECORDS = numbered(
    [
        Record(
            kind="event",
            when="2026-11-26 14:00–15:00",
            title="Réunion budget",
            start=datetime(2026, 11, 26, 14),
            end=datetime(2026, 11, 26, 15),
            target="evt-1",
        ),
        Record(kind="task", when="due 2026-11-25", title="Envoyer les prévisions", target="t-1"),
        Record(kind="reminder", when="2026-11-24 18:00", title="Arroser", target="r-1"),
    ]
)
EVENT, TASK, REMINDER = RECORDS
DINNER = MailItem(
    kind=MailNeed.EVENT,
    title="Dîner chez Paul Martin",
    day=date(2026, 12, 5),
    at=None,
    place="",
    person="Paul Martin",
)
FLOWERS = MailItem(
    kind=MailNeed.TASK,
    title="Acheter des fleurs",
    day=date(2026, 12, 5),
    at=None,
    place="",
    person="",
)
TAXI = MailItem(
    kind=MailNeed.TASK, title="Réserver un taxi", day=None, at=None, place="", person=""
)
ITEMS = (DINNER, FLOWERS, TAXI)


class TestWhatIsKept:
    def test_a_proposal_on_a_listed_record_of_its_kind(self) -> None:
        kept, refused = keep_proposals(
            [" Event_Update : e1 ", "task_delete:T1", "event_update:T1", "task_update:T9"], RECORDS
        )
        assert kept == (
            Proposal(MailProposal.EVENT_UPDATE, EVENT),
            Proposal(MailProposal.TASK_DELETE, TASK),
        )
        assert refused == ("event_update:T1", "task_update:T9")

    def test_each_once_the_most_useful_first_at_most_the_published_number(self) -> None:
        kept, refused = keep_proposals(
            ["reply", "reply", "event_create", "task_create", "reminder_create", "explode"],
            RECORDS,
        )
        assert [proposal.kind for proposal in kept] == [
            MailProposal.REPLY,
            MailProposal.EVENT_CREATE,
            MailProposal.TASK_CREATE,
        ][:MAIL_ANALYSIS_ACTIONS_MAX]
        assert "explode" in refused

    def test_a_creation_carries_no_record(self) -> None:
        kept, _ = keep_proposals(["reminder_create:R1"], RECORDS)
        assert kept == (Proposal(MailProposal.REMINDER_CREATE),)

    def test_a_creation_names_what_the_mail_brings(self) -> None:
        kept, refused = keep_proposals(["task_create:i3", "event_create:I1"], RECORDS, ITEMS)
        assert kept == (
            Proposal(MailProposal.TASK_CREATE, item=TAXI),
            Proposal(MailProposal.EVENT_CREATE, item=DINNER),
        )
        assert refused == ()

    def test_a_creation_naming_a_thing_of_another_kind_is_refused(self) -> None:
        kept, refused = keep_proposals(["event_create:I2", "task_create:I9"], RECORDS, ITEMS)
        assert (kept, refused) == ((), ("event_create:I2", "task_create:I9"))

    def test_a_bare_creation_takes_the_first_thing_of_its_kind_not_proposed(self) -> None:
        kept, _ = keep_proposals(["task_create:I2", "task_create", "event_create"], RECORDS, ITEMS)
        assert kept == (
            Proposal(MailProposal.TASK_CREATE, item=FLOWERS),
            Proposal(MailProposal.TASK_CREATE, item=TAXI),
            Proposal(MailProposal.EVENT_CREATE, item=DINNER),
        )

    def test_a_bare_creation_of_what_the_mail_brings_none_of_stays_bare(self) -> None:
        kept, _ = keep_proposals(["reminder_create"], RECORDS, ITEMS)
        assert kept == (Proposal(MailProposal.REMINDER_CREATE),)


class TestNoReferenceOnScreen:
    def test_a_bracketed_reference_is_taken_out(self) -> None:
        text, repaired = without_refs("Ta réunion budget [E1] est avancée (E1, T1).", RECORDS)
        assert (text, repaired) == ("Ta réunion budget est avancée.", 2)

    def test_a_bare_reference_gives_way_to_its_title(self) -> None:
        text, repaired = without_refs("Pense à T1 avant jeudi.", RECORDS)
        assert (text, repaired) == ('Pense à "Envoyer les prévisions" avant jeudi.', 1)

    def test_whatever_script_surrounds_it_never_inside_a_longer_one(self) -> None:
        text, _ = without_refs("会议E1已改到周四", RECORDS)
        assert "E1" not in text and "Réunion budget" in text
        untouched = "Le vol AF E10 et le ticket SE1 ne sont pas des références."
        assert without_refs(untouched, RECORDS) == (untouched, 0)
        assert without_refs("Rien à signaler.", ()) == ("Rien à signaler.", 0)

    def test_a_reference_to_what_the_mail_brings_gives_way_to_its_title(self) -> None:
        text, repaired = without_refs("Ajoute I1 (I2) à ton agenda.", RECORDS, ITEMS)
        assert (text, repaired) == ('Ajoute "Dîner chez Paul Martin" à ton agenda.', 2)


class TestWhenNoRecordIsKnown:
    def test_an_answer_then_one_creation_per_thing_the_mail_brings(self) -> None:
        assert set(CREATION_OF_NEED) == set(MailNeed), "every need proposes something"
        proposals = proposals_of_sort((MailNeed.REPLY, MailNeed.EVENT, MailNeed.TASK), ITEMS)
        assert (
            proposals
            == (
                Proposal(MailProposal.REPLY),
                Proposal(MailProposal.EVENT_CREATE, item=DINNER),
                Proposal(MailProposal.TASK_CREATE, item=FLOWERS),
                Proposal(MailProposal.TASK_CREATE, item=TAXI),
            )[:MAIL_ANALYSIS_ACTIONS_MAX]
        )
        assert all(proposal.record is None for proposal in proposals)

    def test_a_need_no_item_describes_is_a_bare_creation(self) -> None:
        # A record an earlier version wrote holds what the mail calls for, and no item.
        assert proposals_of_sort((MailNeed.EVENT,), ()) == (Proposal(MailProposal.EVENT_CREATE),)
