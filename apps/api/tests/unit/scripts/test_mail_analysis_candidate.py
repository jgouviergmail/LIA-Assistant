"""The bench measures production (``scripts/mail_analysis/candidate``, since lot L5).

The rules, the schemas and the prompts are production's and tested there
(``tests/unit/domains/mail_analysis``). What is tested here is the TRANSLATION, and that it adds
nothing: the prompt a corpus case is sent is production's own; a corpus record keeps its
reference and its times; what production keeps reaches the judge in the words a label is
written in — dates as ISO, needs as the creations they become, the money as its stated fields,
the urgency of the day the mail arrives, a proposal as ``kind:REF``.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from scripts.mail_analysis.candidate import (
    Record,
    production_records,
    render_brief,
    render_sort,
    settle_brief,
    settle_sorted,
)
from src.core.constants import DYNAMIC_CONTEXT_MARKER
from src.core.prompt_store import read_prompt_file
from src.domains.mail_analysis.brief import MailBrief
from src.domains.mail_analysis.sort import MailSort

pytestmark = pytest.mark.unit

MONDAY = date(2026, 11, 23)
OWN = "camille@courriel.example"
MAIL = {
    "id": "m-1",
    "from": "Claire Martin <claire@atelier.example>",
    "date": "2026-11-23 08:00",
    "subject": "Réunion budget",
    "body": "Peux-tu confirmer ta présence jeudi à 14 h ? Réponds avant mercredi.",
    "to": OWN,
}
RECORDS = (
    Record("E1", "2026-11-26 14:00–15:00", "Réunion budget", "Claire Martin"),
    Record("E2", "2026-11-26 15:30–16:00", "Point hebdo"),
    Record("T1", "due 2026-11-25", "Envoyer les prévisions"),
    Record("R1", "2026-11-24 18:00", "Arroser les plantes"),
)
READER = {"reader_name": "Camille", "language": "fr", "today": MONDAY, "now": "Monday 09:30"}


def _rules(name: str) -> str:
    return read_prompt_file(name).split(DYNAMIC_CONTEXT_MARKER, 1)[0]


class TestThePromptsAreProductions:
    def test_the_sort_and_the_brief_are_sent_production_s_own_rules(self) -> None:
        sort = render_sort(MAIL, own_address=OWN, **READER)
        brief = render_brief(
            MAIL,
            sender={"person": "Claire Martin"},
            thread=(),
            records=RECORDS,
            own_address=OWN,
            event_start="2026-11-26 15:30",
            event_was="2026-11-26 14:00",
            **READER,
        )
        # The rules above the marker are the store's, the published bounds filled in.
        assert sort.split(DYNAMIC_CONTEXT_MARKER, 1)[0].startswith(
            _rules("mail_analysis_sort")[:200]
        )
        assert brief.split(DYNAMIC_CONTEXT_MARKER, 1)[0].startswith(
            _rules("mail_analysis_brief")[:200]
        )
        # The records are listed under the references the corpus labels them by.
        assert "[E1]" in brief and "[T1]" in brief and "[R1]" in brief


def test_a_corpus_record_keeps_its_reference_and_its_times() -> None:
    event, weekly, task, reminder = production_records(RECORDS)
    assert (event.ref, event.kind, event.start, event.end) == (
        "E1",
        "event",
        datetime(2026, 11, 26, 14, 0),
        datetime(2026, 11, 26, 15, 0),
    )
    assert (task.kind, task.start, reminder.kind, reminder.start) == (
        "task",
        None,
        "reminder",
        datetime(2026, 11, 24, 18, 0),
    )
    assert weekly.ref == "E2"


class TestWhatTheJudgeReads:
    def test_a_sort_in_the_words_a_label_is_written_in(self) -> None:
        answer = MailSort(
            nature="action",
            priority="normal",
            summary="Claire te demande de confirmer jeudi 14 h.",
            deadline="2026-11-25",
            reply=True,
            items=[{"kind": "event", "title": "Point", "day": "2026-11-26", "time": "14:00"}],
        )
        kept = settle_sorted(answer, MAIL, today=MONDAY, own_address=OWN)
        # An action due inside the window is urgent the day it arrives (``rules.pressing``).
        assert (kept.nature, kept.priority, kept.category) == ("action", "urgent", "urgent")
        assert (kept.deadline, kept.event_start, kept.event_was) == (
            "2026-11-25",
            "2026-11-26 14:00",
            "",
        )
        assert kept.actions == ("reply", "event_create")

    def test_the_money_as_its_stated_fields_and_noise_clearing_it(self) -> None:
        bill = {**MAIL, "body": "Votre facture de 34,99 € sera prélevée le 5 décembre."}
        paid = settle_sorted(
            MailSort(
                nature="billing",
                bill_merchant="Fibre Plus",
                bill_amount="34,99",
                bill_direction="debit",
                bill_payment="automatic",
            ),
            bill,
            today=MONDAY,
            own_address=OWN,
        )
        assert paid.bill == {
            "merchant": "Fibre Plus",
            "amount": "34,99",
            "direction": "debit",
            "payment": "automatic",
        }
        assert paid.actions == ()
        noise = settle_sorted(
            MailSort(nature="noise", bill_amount="34,99"), bill, today=MONDAY, own_address=OWN
        )
        assert (noise.bill, noise.bill_cleared) == ({}, True)

    def test_a_brief_s_proposals_as_kind_and_reference(self) -> None:
        answer = MailBrief(
            summary="Claire veut décaler ta réunion budget [E1] à 15 h 30.",
            actions=["reply", "event_update:E1", "event_delete:E2", "task_delete:T9"],
        )
        kept = settle_brief(
            answer,
            RECORDS,
            language="fr",
            event_start="2026-11-26 15:30",
            event_was="2026-11-26 14:00",
        )
        assert kept.actions == ("reply", "event_update:E1")
        assert "event_delete:E2" in kept.dropped and "task_delete:T9" in kept.dropped
        assert (kept.collides, kept.refs_repaired, kept.language_fallback) == (("E2",), 1, False)
        assert "[E1]" not in kept.summary
