"""The brief (``mail_analysis.brief``) and the context it reads (``mail_analysis.brief_block``).

What must hold: the events in the way of the appointment and the event it moves are always shown,
the others soonest first under the bound; every section says what it holds or why it holds
nothing — « could not be read » and « nothing is connected » are never « none »; a known name
from an unknown address is said as such; what the appointment runs into is computed and marked,
and never said free on a day read in part; the rules sit above the marker, every placeholder
produced; what is kept of an answer: proposals on listed records of their kind, none on an event
in the way, no reference on screen, the sort's summary when the brief's is in another language;
and the call goes to the brief's own slot, as a short answer, its tokens recorded by the caller's
handler.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.core.constants import (
    DYNAMIC_CONTEXT_MARKER,
    EXTERNAL_CONTENT_CLOSE_TAG,
    MAIL_ANALYSIS_BRIEF_LLM_TYPE,
    MAIL_ANALYSIS_RECORDS_PER_KIND_MAX,
)
from src.domains.mail_analysis import brief
from src.domains.mail_analysis.brief import (
    MailBrief,
    brief_mail,
    render_brief_prompt,
    settle_brief,
)
from src.domains.mail_analysis.brief_block import shown_records
from src.domains.mail_analysis.context import MailContext
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.mail_block import MailForModel, lines
from src.domains.mail_analysis.records import Record
from src.domains.mail_analysis.rules import addressing
from src.domains.mail_analysis.sender import MailSender, SenderContext
from src.domains.mail_analysis.sort import SortContext, SortedMail
from src.domains.mail_analysis.sources import Section
from src.domains.mail_analysis.vocabulary import (
    MailNature,
    MailNeed,
    MailPriority,
    MailProposal,
    SummaryFallback,
)
from src.infrastructure.llm.token_capture import TokenCaptureHandler

pytestmark = pytest.mark.unit

MONDAY = date(2026, 11, 23)
OWN = "camille@courriel.example"
MAIL = MailForModel(
    message_id="m-1",
    sender="Claire Martin <claire@atelier.example>",
    sent="2026-11-23 08:00",
    subject="Budget",
    to=OWN,
    cc="",
    body="Peut-on décaler la réunion budget de jeudi 14 h à 15 h 30 ?",
)
CONTEXT = SortContext(
    reader_name="Camille",
    language="fr",
    today=MONDAY,
    now="Monday 2026-11-23 09:30",
    addressing=addressing(OWN, "", OWN),
    conversation=Section("empty"),
)


def _event(title: str, start: tuple[int, int], end: tuple[int, int]) -> Record:
    return Record(
        kind="event",
        when=f"2026-11-26 {start[0]:02d}:{start[1]:02d}–{end[0]:02d}:{end[1]:02d}",
        title=title,
        start=datetime(2026, 11, 26, *start),
        end=datetime(2026, 11, 26, *end),
        target=title,
    )


BUDGET = _event("Réunion budget", (14, 0), (15, 0))
WEEKLY = _event("Point hebdo", (15, 30), (16, 0))
# Ten quarter-hours of the morning, far from the appointment: more events than a brief is shown.
EARLY = [
    _event(f"Matin {n}", (6 + n // 2, 30 * (n % 2)), (6 + n // 2, 30 * (n % 2) + 15))
    for n in range(10)
]
TASK = Record(kind="task", when="due 2026-11-25", title="Envoyer les prévisions", target="t-1")


def _sorted(start: datetime | None, was: datetime | date | None = None) -> SortedMail:
    return SortedMail(
        nature=MailNature.ACTION,
        priority=MailPriority.NORMAL,
        summary="Claire te propose de décaler la réunion budget à 15 h 30.",
        deadline=None,
        needs=(),
        items=(),
        event_start=start,
        event_on=start.date() if start is not None else None,
        event_was=was,
        bill=None,
        amount_refused=False,
        copy_settled=False,
        pay_settled=False,
        start_refused=False,
    )


MOVED = _sorted(datetime(2026, 11, 26, 15, 30), datetime(2026, 11, 26, 14, 0))


def _context(**changes: Any) -> MailContext:
    known = MailContext(
        sender=SenderContext("used", MailSender("contact", "Claire Martin"), {"person": "Claire"}),
        thread=Section("used", ("2026-11-20 16:40 Claire Martin: Je propose jeudi 14 h.",)),
        events=Section("used", (*EARLY, BUDGET, WEEKLY)),
        tasks=Section("used", (TASK,)),
        reminders=Section("empty"),
    )
    return replace(known, **changes)


def _data(prompt: str) -> str:
    return prompt.split(DYNAMIC_CONTEXT_MARKER, 1)[1]


class TestTheRecordsShown:
    def test_in_the_way_and_moved_always_shown_the_others_under_the_bound(self) -> None:
        shown = shown_records(_context(), MOVED)
        events = [record for record in shown if record.kind == "event"]
        titles = [record.title for record in events]
        assert "Réunion budget" in titles and "Point hebdo" in titles
        assert len(events) == MAIL_ANALYSIS_RECORDS_PER_KIND_MAX
        # In the day's order, numbered per kind, the tasks after.
        assert [record.ref for record in events] == [f"E{n}" for n in range(1, len(events) + 1)]
        assert titles.index("Réunion budget") < titles.index("Point hebdo")
        assert shown[-1].ref == "T1"


class TestThePrompt:
    def test_rules_above_the_marker_the_context_below_every_placeholder_produced(self) -> None:
        prompt = render_brief_prompt(MAIL, CONTEXT, MOVED, _context())
        rules, data = prompt.split(DYNAMIC_CONTEXT_MARKER, 1)
        assert "Claire" not in rules and "Claire" in data
        # No placeholder left (the sender's overview is JSON: its braces are data).
        assert re.search(r"\{[a-z_]+\}", prompt) is None
        assert 'saying "tu" to the reader' in data and "French" in data

    def test_what_the_appointment_runs_into_is_computed_and_marked(self) -> None:
        data = _data(render_brief_prompt(MAIL, CONTEXT, MOVED, _context()))
        assert "starts 2026-11-26 15:30 (earlier: 2026-11-26 14:00)" in data
        assert "it runs into what is marked below" in data
        weekly = next(line for line in data.splitlines() if "Point hebdo" in line)
        assert lines()["overlap_mark"] in weekly
        budget = next(line for line in data.splitlines() if "Réunion budget" in line)
        assert lines()["overlap_mark"] not in budget, "the event moved is never in its own way"

    @pytest.mark.parametrize(
        ("events", "said"),
        [
            (Section("unavailable"), "the reader's calendar of that day could not be read"),
            (Section("used", (BUDGET,), cut=True), "not every event of that day could be read"),
            (Section("used", (BUDGET,)), "it runs into none of the reader's listed events"),
        ],
        ids=["unread", "read in part", "free"],
    )
    def test_a_time_is_never_said_free_on_a_day_not_read_whole(
        self, events: Section[Record], said: str
    ) -> None:
        later = _sorted(datetime(2026, 11, 26, 17, 0))
        assert said in _data(render_brief_prompt(MAIL, CONTEXT, later, _context(events=events)))

    def test_no_appointment_and_a_cancelled_one(self) -> None:
        none = _data(render_brief_prompt(MAIL, CONTEXT, _sorted(None), _context()))
        assert lines()["appointment_none"] in none
        gone = _data(
            render_brief_prompt(MAIL, CONTEXT, _sorted(None, date(2026, 11, 26)), _context())
        )
        assert "cancelled or left without a new day (earlier: 2026-11-26)" in gone

    def test_an_appointment_of_a_day_is_said_and_its_day_read(self) -> None:
        # Measured 2026-11-24: an invitation for « le 05/12 » gave no time, and lost its day.
        dinner = MailItem(
            kind=MailNeed.EVENT,
            title="Dîner chez Paul Martin",
            day=date(2026, 12, 5),
            at=None,
            place="12 rue des Lilas",
            person="Paul Martin",
        )
        invited = replace(_sorted(None), items=(dinner,), event_on=date(2026, 12, 5))
        data = _data(render_brief_prompt(MAIL, CONTEXT, invited, _context()))
        assert "on 2026-12-05, at a time it does not give; what it runs into cannot be" in data
        brought = data.split("(I: item):")[1].split("What is known of the sender")[0]
        assert (
            "I1 event: Dîner chez Paul Martin, on 2026-12-05, place: 12 rue des Lilas, "
            "person: Paul Martin" in brought
        )
        # Read from the mail by a model: external content, like the mail itself.
        assert EXTERNAL_CONTENT_CLOSE_TAG in brought

    def test_a_mail_bringing_nothing_says_so(self) -> None:
        data = _data(render_brief_prompt(MAIL, CONTEXT, _sorted(None), _context()))
        assert (
            data.split("(I: item):")[1].split("What is known")[0].strip() == lines()["items_none"]
        )

    @pytest.mark.parametrize(
        ("sender", "said"),
        [
            (SenderContext("empty", MailSender("unknown")), "nothing_on_record"),
            (SenderContext("unavailable", MailSender("contact", "Claire")), "not_read"),
            (SenderContext("disabled", MailSender("unknown")), "no_address_book"),
        ],
    )
    def test_a_sender_section_says_why_it_holds_nothing(
        self, sender: SenderContext, said: str
    ) -> None:
        data = _data(render_brief_prompt(MAIL, CONTEXT, MOVED, _context(sender=sender)))
        assert lines()[said] in data.split("Earlier messages")[0]

    def test_a_known_name_from_an_unknown_address_is_said_as_such(self) -> None:
        impostor = SenderContext("used", MailSender("name_only", "Claire Martin"))
        data = _data(render_brief_prompt(MAIL, CONTEXT, MOVED, _context(sender=impostor)))
        assert lines()["name_only"].format(name="Claire Martin") in data

    def test_an_unread_or_unconnected_source_is_never_none(self) -> None:
        data = _data(
            render_brief_prompt(
                MAIL,
                CONTEXT,
                MOVED,
                _context(
                    thread=Section("unavailable"),
                    tasks=Section("disabled"),
                    reminders=Section("unavailable"),
                ),
            )
        )
        thread = data.split("Earlier messages of the same conversation:")[1].split("The reader's")[
            0
        ]
        assert lines()["not_read"] in thread
        records = data.split("(E: calendar event, T: task, R: reminder):")[1]
        assert lines()["source_not_connected"].format(source=lines()["source_tasks"]) in records
        assert lines()["source_not_read"].format(source=lines()["source_reminders"]) in records


class TestTheSettlement:
    def test_what_is_kept_of_an_answer(self) -> None:
        records = shown_records(_context(), MOVED)
        budget = next(record for record in records if record.title == "Réunion budget")
        weekly = next(record for record in records if record.title == "Point hebdo")
        answer = MailBrief(
            summary=f"Claire veut décaler ta réunion budget [{budget.ref}] à 15 h 30.",
            actions=["reply", f"event_update:{budget.ref}", f"event_delete:{weekly.ref}", "T9"],
        )
        kept = settle_brief(answer, records, MOVED, language="fr", read="")
        assert [proposal.kind for proposal in kept.proposals] == [
            MailProposal.REPLY,
            MailProposal.EVENT_UPDATE,
        ]
        # The weekly meeting is in the way of the moved one: the mail never changes it.
        assert f"event_delete:{weekly.ref}" in kept.refused and "T9" in kept.refused
        assert kept.summary == "Claire veut décaler ta réunion budget à 15 h 30."
        assert kept.refs_repaired == 1 and kept.fallback is None
        assert [record.title for record in kept.collides] == ["Point hebdo"]

    @pytest.mark.parametrize(
        ("summary", "why"),
        [
            ("Claire wants to move your budget meeting to 3:30 pm.", SummaryFallback.LANGUAGE),
            ("   ", SummaryFallback.EMPTY),
            # Measured 2026-11-24: a summary written as if its UTF-8 had been mis-read.
            (
                "Claire veut d"
                + chr(0x0102)
                + chr(0x00A9)
                + "caler ta r"
                + chr(0x0102)
                + chr(0x00A9)
                + "union.",
                SummaryFallback.GARBLED,
            ),
        ],
    )
    def test_a_brief_that_cannot_stand_gives_way_to_the_sort_s_summary(
        self, summary: str, why: SummaryFallback
    ) -> None:
        kept = settle_brief(MailBrief(summary=summary), (), MOVED, language="fr", read="")
        assert (kept.summary, kept.fallback) == (MOVED.summary, why)

    def test_a_mis_encoding_the_brief_read_is_quoted_faithfully(self) -> None:
        quoted = (
            "Claire cite l'objet "
            + chr(0x0102)
            + chr(0x00A9)
            + "t"
            + chr(0x0102)
            + chr(0x00A9)
            + "."
        )
        kept = settle_brief(MailBrief(summary=quoted), (), MOVED, language="fr", read=quoted)
        assert (kept.summary, kept.fallback) == (quoted, None)

    def test_a_creation_carries_what_the_mail_brings(self) -> None:
        dinner = MailItem(
            kind=MailNeed.EVENT,
            title="Dîner chez Paul Martin",
            day=date(2026, 12, 5),
            at=None,
            place="",
            person="Paul Martin",
        )
        flowers = MailItem(
            kind=MailNeed.TASK,
            title="Acheter des fleurs",
            day=date(2026, 12, 5),
            at=None,
            place="",
            person="",
        )
        invited = replace(
            MOVED,
            items=(dinner, flowers),
            event_start=None,
            event_on=date(2026, 12, 5),
            event_was=None,
        )
        answer = MailBrief(
            summary="Paul t'invite à dîner le 5 décembre (I1).",
            actions=["event_create:I1", "task_create"],
        )
        kept = settle_brief(answer, (), invited, language="fr", read="")
        assert [(proposal.kind, proposal.item) for proposal in kept.proposals] == [
            (MailProposal.EVENT_CREATE, dinner),
            (MailProposal.TASK_CREATE, flowers),
        ]
        assert kept.summary == "Paul t'invite à dîner le 5 décembre."


async def test_the_call_goes_to_the_brief_s_slot_as_a_short_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    person = uuid4()
    config = MagicMock(provider="some-provider")
    asked = MagicMock(return_value=config)
    llm = object()
    door = AsyncMock(
        return_value=MailBrief(summary="Claire te propose 15 h 30.", actions=["reply"])
    )
    monkeypatch.setattr(brief, "short_answer_config", asked)
    monkeypatch.setattr(brief, "get_llm", MagicMock(return_value=llm))
    monkeypatch.setattr(brief, "get_structured_output", door)
    tokens = TokenCaptureHandler()

    kept = await brief_mail(MAIL, CONTEXT, MOVED, _context(), user_id=person, tokens=tokens)

    asked.assert_called_once_with(MAIL_ANALYSIS_BRIEF_LLM_TYPE)
    sent_llm, messages, schema, provider = door.await_args.args
    assert (sent_llm, schema, provider) == (llm, MailBrief, "some-provider")
    kwargs = door.await_args.kwargs
    assert (kwargs["node_name"], kwargs["user_id"]) == (brief.BRIEF_NODE, person)
    assert kwargs["config"]["callbacks"] == [tokens]
    rules, data = (str(message.content) for message in messages)
    assert "actions:" in rules and "Claire" in data
    assert (kept.summary, [p.kind for p in kept.proposals]) == (
        "Claire te propose 15 h 30.",
        [MailProposal.REPLY],
    )
