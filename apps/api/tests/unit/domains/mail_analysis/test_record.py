"""What a row keeps of its analysis (``mail_analysis.record``).

What must hold: everything a row's screen and its gestures read survives the encryption —
a round trip over EVERY field, proposals and their targets included (a field written on one
side and lost on the other is lost at every reading); a brief's words and proposals win over
the sort's, the sort's needs become creations when no brief read the records; a record an
older version wrote is read with what it lacks at its defaults; and a value that is no record
of ours is no analysis, never a crash.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time

import pytest

from src.core.security.utils import encrypt_data
from src.domains.mail_analysis.brief import BriefedMail
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.proposals import Proposal
from src.domains.mail_analysis.record import (
    RECORD_VERSION,
    AnalysisRecord,
    RecordedBill,
    RecordedItem,
    RecordedLabel,
    RecordedProposal,
    RecordedTarget,
    open_record,
    recorded,
    seal_record,
)
from src.domains.mail_analysis.records import Record
from src.domains.mail_analysis.sender import MailSender
from src.domains.mail_analysis.sort import Bill, SortedMail
from src.domains.mail_analysis.vocabulary import (
    BillDirection,
    BillPayment,
    BillRecurrence,
    MailNature,
    MailNeed,
    MailPriority,
    MailProposal,
)

pytestmark = pytest.mark.unit

BUDGET = Record(
    kind="event",
    when="2026-11-26 14:00–15:00",
    title="Réunion budget",
    start=datetime(2026, 11, 26, 14),
    end=datetime(2026, 11, 26, 15),
    target="evt-1",
    container="cal-main",
    ref="E1",
)
WEEKLY = Record(kind="event", when="2026-11-26 15:30–16:00", title="Point hebdo", ref="E2")
SORTED = SortedMail(
    nature=MailNature.ACTION,
    priority=MailPriority.URGENT,
    summary="Claire te propose de décaler la réunion budget.",
    deadline=date(2026, 11, 25),
    needs=(MailNeed.REPLY, MailNeed.EVENT),
    items=(),
    event_start=datetime(2026, 11, 26, 15, 30),
    event_on=date(2026, 11, 26),
    event_was=datetime(2026, 11, 26, 14, 0),
    bill=Bill(
        merchant="Fibre Plus",
        subject="abonnement",
        direction=BillDirection.DEBIT,
        amount="34,99",
        currency="EUR",
        recurrence=BillRecurrence.MONTHLY,
        payment=BillPayment.AUTOMATIC,
    ),
    amount_refused=False,
    copy_settled=False,
    pay_settled=False,
    start_refused=False,
)
#: A thing the mail brings, every field set off its default.
ITEM = RecordedItem(
    kind=MailNeed.TASK,
    title="Acheter des fleurs",
    day=date(2026, 12, 5),
    at=time(18, 0),
    place="Fleuriste",
    person="Paul Martin",
)
BRIEFED = BriefedMail(
    summary="Claire veut décaler ta réunion budget à 15 h 30 ; ton point hebdo est en travers.",
    proposals=(Proposal(MailProposal.REPLY), Proposal(MailProposal.EVENT_UPDATE, BUDGET)),
    refused=("event_delete:E2",),
    refs_repaired=1,
    collides=(WEEKLY,),
    fallback=None,
)


def test_every_field_survives_the_encryption() -> None:
    record = AnalysisRecord(
        summary="Un résumé.",
        briefed=True,
        needs=[MailNeed.REPLY, MailNeed.TASK],
        items=[ITEM],
        proposals=[
            RecordedProposal(kind=MailProposal.REPLY, item=ITEM),
            RecordedProposal(
                kind=MailProposal.TASK_UPDATE,
                record=RecordedTarget(
                    kind="task", target="t-1", container="list-1", title="Envoyer", when="due x"
                ),
            ),
        ],
        bill=RecordedBill(
            merchant="m",
            subject="s",
            direction=BillDirection.CREDIT,
            amount="12,00",
            currency="EUR",
            recurrence=BillRecurrence.YEARLY,
            payment=BillPayment.PAID,
        ),
        event_start=datetime(2026, 11, 26, 15, 30),
        event_on=date(2026, 11, 26),
        event_was_at=datetime(2026, 11, 26, 14, 0),
        event_was_on=date(2026, 11, 26),
        in_the_way=[RecordedTarget(kind="event", target="e2", title="Point", when="w")],
        sender="name_only",
        sender_name="Claire Martin",
        label=RecordedLabel(kind="label", ref="Label_1", name="Factures"),
    )
    # Every field is set off its default: a field lost on either side fails the equality.
    assert all(
        getattr(record, name) != field.default
        for name, field in AnalysisRecord.model_fields.items()
        if name != "version"
    )
    assert open_record(seal_record(record)) == record


class TestWhatIsRecorded:
    def test_the_label_the_sort_proposed_is_recorded_as_the_tools_door_takes_it(self) -> None:
        from dataclasses import replace

        from src.domains.mail_analysis.labels import ChosenLabel

        labelled = replace(SORTED, label=ChosenLabel(kind="label", ref="Label_1", name="Factures"))

        assert recorded(labelled, None, MailSender("unknown", "")).label == RecordedLabel(
            kind="label", ref="Label_1", name="Factures"
        )
        assert recorded(SORTED, None, MailSender("unknown", "")).label is None

    def test_a_brief_s_words_and_proposals_win(self) -> None:
        record = recorded(SORTED, BRIEFED, MailSender("contact", "Claire Martin"))
        assert (record.summary, record.briefed) == (BRIEFED.summary, True)
        assert [p.kind for p in record.proposals] == [MailProposal.REPLY, MailProposal.EVENT_UPDATE]
        target = record.proposals[1].record
        assert target is not None
        assert (target.target, target.container, target.title) == (
            "evt-1",
            "cal-main",
            "Réunion budget",
        )
        assert [event.title for event in record.in_the_way] == ["Point hebdo"]
        assert (record.sender, record.sender_name) == ("contact", "Claire Martin")
        assert (record.event_start, record.event_was_at, record.event_was_on) == (
            datetime(2026, 11, 26, 15, 30),
            datetime(2026, 11, 26, 14, 0),
            None,
        )

    def test_what_the_mail_brings_is_recorded_and_its_creations_carry_it(self) -> None:
        dinner = MailItem(
            kind=MailNeed.EVENT,
            title="Dîner chez Paul Martin",
            day=date(2026, 12, 5),
            at=None,
            place="",
            person="Paul Martin",
        )
        invited = replace(
            SORTED,
            needs=(MailNeed.EVENT,),
            items=(dinner,),
            event_start=None,
            event_on=date(2026, 12, 5),
            event_was=None,
        )
        record = recorded(invited, None, MailSender("unknown"))
        assert [item.item() for item in record.items] == [dinner]
        assert record.event_on == date(2026, 12, 5)
        (creation,) = record.proposals
        assert creation.kind is MailProposal.EVENT_CREATE
        assert creation.item is not None and creation.item.item() == dinner
        assert open_record(seal_record(record)) == record

    def test_a_record_an_earlier_version_wrote_is_read_with_what_it_lacks_empty(self) -> None:
        older = AnalysisRecord.model_validate(
            {"version": 1, "summary": "Un résumé.", "needs": ["event"], "language_fallback": True}
        )
        assert (older.items, older.event_on, older.summary) == ([], None, "Un résumé.")

    def test_without_a_brief_the_needs_become_creations(self) -> None:
        record = recorded(SORTED, None, MailSender("unknown"))
        assert (record.summary, record.briefed) == (SORTED.summary, False)
        assert [p.kind for p in record.proposals] == [
            MailProposal.REPLY,
            MailProposal.EVENT_CREATE,
        ]
        assert record.bill is not None and record.bill.amount == "34,99"
        assert record.needs == [MailNeed.REPLY, MailNeed.EVENT]

    def test_an_earlier_day_alone_is_kept_as_a_day(self) -> None:
        record = recorded(
            SortedMail(
                nature=SORTED.nature,
                priority=SORTED.priority,
                summary=SORTED.summary,
                deadline=None,
                needs=(),
                items=(),
                event_start=None,
                event_on=None,
                event_was=date(2026, 11, 26),
                bill=None,
                amount_refused=False,
                copy_settled=False,
                pay_settled=False,
                start_refused=False,
            ),
            None,
            MailSender("unknown"),
        )
        assert (record.event_was_at, record.event_was_on) == (None, date(2026, 11, 26))


class TestReadingBack:
    def test_a_record_an_older_version_wrote_is_read_with_its_defaults(self) -> None:
        old = encrypt_data('{"version": 0, "summary": "Ancien.", "a_field_since_dropped": 1}')
        record = open_record(old)
        assert record is not None
        assert (record.version, record.summary, record.proposals, record.sender) == (
            0,
            "Ancien.",
            [],
            "unknown",
        )
        assert RECORD_VERSION >= 1

    @pytest.mark.parametrize(
        "sealed",
        ["not-even-encrypted", encrypt_data("[1, 2]"), encrypt_data('{"needs": [7]}')],
        # Stable ids: an encrypted value differs at every collection, and parallel workers
        # must collect the same tests.
        ids=["not encrypted", "not an object", "a field of the wrong type"],
    )
    def test_a_value_that_is_no_record_is_no_analysis(self, sealed: str) -> None:
        assert open_record(sealed) is None
