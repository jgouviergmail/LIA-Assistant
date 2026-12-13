"""The executor's two pure rules: when a failed step is tried again, and a kept sort read back.

What must hold: each failure waits the delay of its rank, and the last one allowed is the last
(the bound read from the constants, never written here); a sort written with its record is read
back as it was decided — its appointment's time or day alike —, and a row holding no readable
record holds no sort, so it is sorted again rather than briefed on nothing.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

import pytest

from src.core.constants import (
    MAIL_ANALYSIS_ATTEMPTS_MAX,
    MAIL_ANALYSIS_RETRY_MINUTES,
    MAIL_ANALYSIS_ROWS_PER_RUN,
)
from src.domains.mail_analysis.executor import Analysed, retry_at, sorted_of
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.record import recorded, seal_record
from src.domains.mail_analysis.repository import ClaimedRow
from src.domains.mail_analysis.sender import MailSender
from src.domains.mail_analysis.sort import Bill, SortedMail
from src.domains.mail_analysis.vocabulary import (
    BillDirection,
    BillPayment,
    MailAnalysisStatus,
    MailNature,
    MailNeed,
    MailPriority,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 24, 10, 0, tzinfo=UTC)


def _sorted(**changes: object) -> SortedMail:
    values: dict[str, object] = {
        "nature": MailNature.ACTION,
        "priority": MailPriority.IMPORTANT,
        "summary": "Règle la facture avant vendredi.",
        "deadline": date(2026, 11, 28),
        "needs": (MailNeed.TASK, MailNeed.REPLY),
        "items": (
            MailItem(
                kind=MailNeed.TASK,
                title="Régler la facture",
                day=date(2026, 11, 28),
                at=time(9, 0),
                place="Agence",
                person="Paul Martin",
            ),
        ),
        "event_start": datetime(2026, 11, 27, 9, 30),
        "event_on": date(2026, 11, 27),
        "event_was": date(2026, 11, 25),
        "bill": Bill(
            merchant="Fibre Plus",
            subject="Abonnement",
            direction=BillDirection.DEBIT,
            amount="186,00",
            currency="EUR",
            recurrence=None,
            payment=BillPayment.BY_HAND,
        ),
        "amount_refused": False,
        "copy_settled": False,
        "pay_settled": False,
        "start_refused": False,
        **changes,
    }
    return SortedMail(**values)  # type: ignore[arg-type]


def _row(sorted_mail: SortedMail | None, *, sealed: str | None = None) -> ClaimedRow:
    if sorted_mail is not None and sealed is None:
        sealed = seal_record(recorded(sorted_mail, None, MailSender("unknown")))
    return ClaimedRow(
        id=uuid4(),
        message_id="m1",
        status=MailAnalysisStatus.SORTED,
        received_at=NOW,
        attempts=1,
        nature=sorted_mail.nature if sorted_mail else MailNature.ACTION,
        priority=sorted_mail.priority if sorted_mail else MailPriority.NORMAL,
        deadline_on=sorted_mail.deadline if sorted_mail else None,
        analysis_encrypted=sealed,
    )


class TestRetryAt:
    def test_each_failure_waits_the_delay_of_its_rank_until_the_last_allowed(self) -> None:
        waits = [retry_at(attempts, NOW) for attempts in range(MAIL_ANALYSIS_ATTEMPTS_MAX)]

        expected = [
            NOW + timedelta(minutes=MAIL_ANALYSIS_RETRY_MINUTES[rank])
            for rank in range(MAIL_ANALYSIS_ATTEMPTS_MAX - 1)
        ]
        assert waits == [*expected, None]

    def test_past_the_bound_there_is_no_next_attempt(self) -> None:
        assert retry_at(MAIL_ANALYSIS_ATTEMPTS_MAX + 4, NOW) is None

    def test_every_delay_is_one_an_attempt_waits(self) -> None:
        # One delay per attempt after the first: a delay no attempt reaches is a promise the
        # runbook would make and the code would not keep.
        assert len(MAIL_ANALYSIS_RETRY_MINUTES) == MAIL_ANALYSIS_ATTEMPTS_MAX - 1


class TestSortedOf:
    @pytest.mark.parametrize(
        "was", [date(2026, 11, 25), datetime(2026, 11, 25, 16, 0), None], ids=str
    )
    def test_a_kept_sort_reads_back_as_it_was_decided(self, was: object) -> None:
        decided = _sorted(event_was=was)

        assert sorted_of(_row(decided)) == decided

    def test_an_appointment_of_a_day_reads_back_with_its_day(self) -> None:
        decided = _sorted(event_start=None, event_on=date(2026, 12, 5), event_was=None)

        assert sorted_of(_row(decided)) == decided

    def test_the_label_proposed_reads_back_with_the_sort(self) -> None:
        """A row whose brief is due keeps the label its sort proposed (owner, 2026-12-12)."""
        from src.domains.mail_analysis.labels import ChosenLabel

        decided = replace(
            _sorted(), label=ChosenLabel(kind="folder", ref="Factures", name="Factures")
        )

        assert sorted_of(_row(decided)) == decided

    def test_a_row_holding_no_readable_record_holds_no_sort(self) -> None:
        assert sorted_of(_row(None)) is None
        assert sorted_of(_row(None, sealed="not a record of ours")) is None


def test_a_run_has_more_only_when_it_ended_on_its_bound() -> None:
    assert Analysed(claimed=MAIL_ANALYSIS_ROWS_PER_RUN).more
    assert not Analysed(claimed=MAIL_ANALYSIS_ROWS_PER_RUN - 1).more
    assert not Analysed(claimed=MAIL_ANALYSIS_ROWS_PER_RUN, stopped="ceiling").more
