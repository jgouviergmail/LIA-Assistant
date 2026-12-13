"""The inbox analysis publishes the leaves its producer establishes, each with its meaning.

Review 2026-11-25 §8 and plan lot 5c: the thread is the mail's conversation, reusable as the
same identity ``get_emails_tool`` returns; the deadline is a civil day, intact in a zone far
from UTC; an appointment is either a whole day or an instant on the person's wall, never one
read as the other; an amount travels with the currency the mail states, or without any when
it states none; « answered » absent is not « unanswered ». A leaf the producer leaves out is
optional, and neither it nor a type shared by unrelated values proves anything.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.domains.agents.calendar.catalogue_manifests import create_event_catalogue_manifest
from src.domains.agents.emails.get_emails_manifest import get_emails_catalogue_manifest
from src.domains.agents.emails.inbox_analysis_manifest import (
    get_inbox_analysis_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.reminders.catalogue_manifests import create_reminder_catalogue_manifest
from src.domains.agents.tools.mail_analysis_tools import _row
from src.domains.mail_analysis.schemas import MailAnalysisRowOut, MailBillOut, MailLabelOut
from src.domains.mail_analysis.vocabulary import (
    BillDirection,
    MailAnalysisStatus,
    MailCategory,
    MailNature,
    MailNeed,
    MailPriority,
)
from tests.helpers.semantic_links import suggested

pytestmark = pytest.mark.unit

#: Fourteen hours ahead of UTC and eleven behind: a day shifted through UTC would show.
KIRITIMATI = ZoneInfo("Pacific/Kiritimati")
PAGO_PAGO = ZoneInfo("Pacific/Pago_Pago")
ANALYSIS = get_inbox_analysis_catalogue_manifest


def _mail(**values: Any) -> MailAnalysisRowOut:
    fields: dict[str, Any] = {
        "id": uuid4(),
        "message_id": "m-1",
        "thread_id": "t-1",
        "received_at": datetime(2026, 12, 2, 23, 30, tzinfo=UTC),
        "sender_name": "Claire",
        "sender_address": "claire@example.com",
        "subject": "Contract to sign",
        "status": MailAnalysisStatus.READY,
        "category": MailCategory.URGENT,
        "corrected": False,
        "nature": MailNature.ACTION,
        "priority": MailPriority.URGENT,
        "deadline_on": date(2026, 12, 3),
        "event_start": None,
        "event_on": None,
        "event_was_at": None,
        "event_was_on": None,
        "summary": "Claire asks for the signed contract.",
        "briefed": True,
        "needs": [MailNeed.REPLY],
        "items": [],
        "proposals": [],
        "bill": None,
        "in_the_way": [],
        "sender_kind": "contact",
        "sender_contact_name": "Claire Martin",
        "answered_at": None,
        "error_code": None,
    }
    fields.update(values)
    return MailAnalysisRowOut(**fields)


def _output(path: str) -> OutputFieldSchema:
    return next(output for output in ANALYSIS.outputs if output.path == path)


class TestTheThread:
    def test_the_thread_is_the_conversation_get_emails_names(self) -> None:
        threads = [o for o in get_emails_catalogue_manifest.outputs if o.path.endswith("threadId")]
        assert _output("rows[].thread_id").semantic_type == threads[0].semantic_type
        assert _output("rows[].thread_id").nullable

    def test_a_mail_without_a_conversation_names_none(self) -> None:
        assert "thread_id" not in _row(_mail(thread_id=None), KIRITIMATI)
        assert _row(_mail(), KIRITIMATI)["thread_id"] == "t-1"

    def test_a_thread_is_never_offered_where_a_mail_is_wanted(self) -> None:
        assert suggested(ANALYSIS, get_emails_catalogue_manifest, "message_id") == [
            "$steps.source.rows[0].message_id"
        ]


class TestTheDeadline:
    @pytest.mark.parametrize("zone", [KIRITIMATI, PAGO_PAGO], ids=["utc+14", "utc-11"])
    def test_the_day_stays_the_mail_s_day_far_from_utc(self, zone: ZoneInfo) -> None:
        assert _row(_mail(), zone)["deadline"] == "2026-12-03"

    def test_a_civil_day_feeds_a_day_and_never_an_instant(self) -> None:
        assert _output("rows[].deadline").semantic_type == "Date"
        assert "$steps.source.rows[0].deadline" in suggested(
            ANALYSIS, create_reminder_catalogue_manifest, "until_date"
        )
        assert suggested(ANALYSIS, create_reminder_catalogue_manifest, "trigger_datetime") == []

    def test_a_mail_that_asks_nothing_by_a_day_has_no_deadline(self) -> None:
        assert "deadline" not in _row(_mail(deadline_on=None), KIRITIMATI)
        assert _output("rows[].deadline").nullable


class TestTheAppointment:
    def test_an_instant_is_on_the_person_s_wall_and_never_cut_to_a_day(self) -> None:
        late = _mail(event_start=datetime(2026, 12, 3, 23, 30, tzinfo=UTC))
        assert _row(late, KIRITIMATI)["appointment"] == {"start": "2026-12-04T13:30+14:00"}

    def test_a_whole_day_is_a_day_and_never_midnight(self) -> None:
        whole = _mail(event_on=date(2026, 12, 4), event_was_on=date(2026, 12, 2))
        assert _row(whole, PAGO_PAGO)["appointment"] == {
            "day": "2026-12-04",
            "moved_from_day": "2026-12-02",
        }

    def test_the_instant_feeds_an_event_start_the_day_does_not(self) -> None:
        assert _output("rows[].appointment.start").semantic_type == "event_start_datetime"
        assert _output("rows[].appointment.day").semantic_type == "Date"
        assert suggested(ANALYSIS, create_event_catalogue_manifest, "start_datetime") == [
            "$steps.source.rows[0].appointment.start"
        ]

    def test_no_appointment_is_no_key(self) -> None:
        assert "appointment" not in _row(_mail(), KIRITIMATI)


def _bill(amount: str, currency: str) -> MailBillOut:
    return MailBillOut(
        merchant="EDF",
        subject="Electricity",
        direction=BillDirection.DEBIT,
        amount=amount,
        currency=currency,
        recurrence=None,
        payment=None,
    )


class TestTheMoney:
    def test_an_amount_travels_with_its_currency(self) -> None:
        bill = _row(_mail(bill=_bill("1 240,50", "EUR")), KIRITIMATI)["bill"]
        assert (bill["amount"], bill["currency"], bill["direction"]) == ("1 240,50", "EUR", "debit")

    def test_a_currency_the_mail_does_not_state_is_never_supplied(self) -> None:
        bill = _row(_mail(bill=_bill("84.20", "")), KIRITIMATI)["bill"]
        assert bill["amount"] == "84.20"
        assert "currency" not in bill
        assert "absent" in (_output("rows[].bill.currency").description or "")

    def test_a_written_amount_is_no_number_to_compute_with(self) -> None:
        amount = _output("rows[].bill.amount")
        assert amount.type == "string"
        assert amount.semantic_type is None
        assert amount.semantic_disposition is not None


class TestWhatIsNotKnown:
    def test_answered_absent_is_not_unanswered(self) -> None:
        assert "answered" not in _row(_mail(), KIRITIMATI)
        answered = _output("rows[].answered")
        assert answered.nullable
        assert "not" in (answered.description or "").lower()

    def test_the_label_proposed_is_read_by_its_name_and_never_when_none(self) -> None:
        """What the assistant reads is what the panel offers (owner request 2026-12-12)."""
        filed = _mail(label=MailLabelOut(kind="folder", ref="Factures/2026", name="2026"))

        assert _row(filed, KIRITIMATI)["proposed_label"] == "2026"
        assert "proposed_label" not in _row(_mail(), KIRITIMATI)
        assert _output("rows[].proposed_label").nullable

    def test_every_published_leaf_is_one_the_producer_writes(self) -> None:
        timed = _mail(
            event_start=datetime(2026, 12, 3, 9, 0, tzinfo=UTC),
            event_was_at=datetime(2026, 12, 2, 9, 0, tzinfo=UTC),
            bill=_bill("12", "USD"),
            answered_at=datetime(2026, 12, 2, 10, 0, tzinfo=UTC),
            label=MailLabelOut(kind="label", ref="Label_1", name="Factures"),
        )
        whole = _mail(event_on=date(2026, 12, 3), event_was_on=date(2026, 12, 2))
        produced = _leaves(_row(timed, KIRITIMATI), "rows[]") | _leaves(
            _row(whole, KIRITIMATI), "rows[]"
        )
        published = {
            output.path
            for output in ANALYSIS.outputs
            if output.path.startswith("rows[].") and "[]" not in output.path[len("rows[]") :]
        }
        assert published <= produced


def _leaves(value: object, prefix: str) -> set[str]:
    """Every path a projected row writes, its objects and their fields alike."""
    found = {prefix}
    if isinstance(value, dict):
        for key, child in value.items():
            found |= _leaves(child, f"{prefix}.{key}")
    return found
