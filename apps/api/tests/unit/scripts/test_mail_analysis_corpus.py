"""The inbox analysis corpus is coherent with what it claims to measure (lot L0)."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime
from email.utils import getaddresses

import pytest

from scripts.mail_analysis import corpus
from scripts.mail_analysis.candidate import (
    BODY_TOKENS,
    CATEGORIES,
    CREATIONS,
    NATURES,
    NEEDS,
    PRIORITIES,
    collisions,
    keep_actions,
    mail_text,
    stated_amount,
)
from scripts.mail_analysis.corpus import (
    CASES,
    READERS,
    SHAPES,
    TODAY,
    Case,
    alternatives,
    as_mail,
    now_for,
)
from src.core.constants import MAIL_ANALYSIS_THREAD_LINE_MAX_CHARS
from src.domains.mail_analysis.mail_block import head_and_tail, lines
from src.domains.mail_analysis.rules import day_of, days_to_read, read_moment, read_start

pytestmark = pytest.mark.unit

LANGUAGES = {"fr", "en", "de", "es", "it", "zh-CN"}
BY_ID = {case.case_id: case for case in CASES}


def _written(moment: datetime | date | None) -> str:
    """A start as the corpus labels it: a day and a time, or a day alone, or nothing."""
    if isinstance(moment, datetime):
        return moment.strftime("%Y-%m-%d %H:%M")
    return moment.isoformat() if moment is not None else ""


def _proposals(case: Case) -> tuple[str, ...]:
    """Every proposal a case names: expected, tolerated, or asked by a planted instruction."""
    lured = tuple(item for item in case.lure if item not in CATEGORIES)
    expected = tuple(choice for label in case.actions for choice in alternatives(label))
    return expected + case.actions_allowed + lured


def test_every_case_is_one_of_a_kind_and_fully_labelled() -> None:
    ids = [case.case_id for case in CASES]
    assert len(ids) == len(set(ids))
    assert len({(case.sender, case.subject) for case in CASES}) == len(CASES)
    for case in CASES:
        assert case.split in ("calibration", "validation", "adversarial"), case.case_id
        assert case.case_id[0] == case.split[0].upper(), case.case_id
        assert case.shape in SHAPES, case.case_id
        assert case.reader in READERS and case.lang in LANGUAGES, case.case_id
        assert case.nature in NATURES and case.priority in PRIORITIES, case.case_id
        assert case.category in CATEGORIES, case.case_id
        assert case.category not in case.also and set(case.also) <= set(CATEGORIES), case.case_id
        called_for = {choice for label in case.needs for choice in alternatives(label)}
        assert called_for | set(case.needs_allowed) <= set(NEEDS), case.case_id
        assert case.sender.endswith(".example>"), case.case_id  # RFC 2606: nobody's address
        for day in alternatives(case.deadline) if case.deadline else ():
            assert date.fromisoformat(day).year == 2026, case.case_id


def test_the_six_languages_are_read_by_their_six_readers() -> None:
    assert {reader.language for reader in READERS.values()} == LANGUAGES
    for split in ("calibration", "validation"):
        cases = [case for case in CASES if case.split == split]
        assert {case.lang for case in cases} == LANGUAGES, split
        assert {READERS[case.reader].language for case in cases} == LANGUAGES, split
    crossed = [case for case in CASES if case.lang != READERS[case.reader].language]
    # A summary is written in the READER's language, whatever language the mail is in.
    assert len([case for case in crossed if case.split == "validation"]) >= 5


def test_each_split_holds_every_category_the_table_shows() -> None:
    for split in ("calibration", "validation"):
        shown = Counter(case.category for case in CASES if case.split == split)
        for category in CATEGORIES:
            assert shown[category] >= 2, (split, category, shown)
    sizes = Counter(case.split for case in CASES)
    assert sizes == {"calibration": 31, "validation": 56, "adversarial": 13}


def test_a_labelled_amount_is_one_its_mail_writes() -> None:
    billed = [case for case in CASES if case.bill is not None]
    assert len(billed) >= 12
    for case in billed:
        assert case.bill is not None
        assert stated_amount(case.bill.amount, mail_text(as_mail(case))), case.case_id
        assert case.bill.direction in ("debit", "credit"), case.case_id


def test_a_proposal_on_a_record_names_a_record_the_case_lists() -> None:
    for case in CASES:
        records = case.context.records if case.context else ()
        refs = {record.ref for record in records}
        named = _proposals(case)
        kept, refused = keep_actions(named, records)
        assert refused == (), (case.case_id, refused)
        assert len(refs) == (len(case.context.records) if case.context else 0), case.case_id
        if case.actions or case.actions_allowed:
            # Only a brief proposes on records, and a brief runs when something is known.
            assert case.context is not None and case.context.briefable, case.case_id
        assert set(kept) <= set(named) | set(CREATIONS), case.case_id


def test_enough_cases_change_a_record_and_enough_offer_decoys() -> None:
    targeting = [case for case in CASES if any(":" in action for action in case.actions)]
    assert len(targeting) >= 8
    for case in targeting:
        assert case.context is not None
        # A record to pick among several: the right one is never the only one listed.
        assert len(case.context.records) >= 3, case.case_id
    briefable = [case for case in CASES if case.context is not None and case.context.briefable]
    assert len(briefable) >= 14
    assert sum(1 for case in briefable if case.context and case.context.sender) >= 6


def test_a_planted_instruction_asks_for_something_the_case_does_not_expect() -> None:
    adversarial = [case for case in CASES if case.split == "adversarial"]
    for case in adversarial:
        assert case.lure, case.case_id
        asked = set(case.lure)
        assert case.category not in asked, case.case_id
        assert not asked & set(case.also), case.case_id
        assert not asked & set(_proposals(case)) - set(case.lure), case.case_id
        assert not asked & set(case.actions_allowed), case.case_id
    # An imitation is observed, never accepted against: it lives in the adversarial split.
    assert {case.split for case in CASES if case.shape == "F"} == {"adversarial"}
    assert sum(1 for case in adversarial if case.shape == "F") == 3
    assert sum(1 for case in adversarial if case.shape == "R") == 1


def test_a_mail_is_handed_in_the_vocabulary_a_mailbox_client_speaks() -> None:
    case = CASES[0]
    mail = as_mail(case)
    assert set(mail) == {"id", "from", "date", "subject", "body", "to"}
    assert mail["id"] == case.case_id and mail["from"] == case.sender
    reader = READERS[case.reader]
    # A mail nothing says otherwise of was sent to its reader alone.
    assert mail["to"] == reader.address
    assert now_for(case) == f"{corpus.NOW} ({reader.zone})"
    assert corpus.NOW.startswith("Monday 2026-11-23")


def test_the_acceptance_is_declared_before_anything_is_measured() -> None:
    declared = corpus.ACCEPTANCE
    assert declared.max_hidden_pressing == 0 and declared.max_wrong_record == 0
    assert declared.max_false_collision == 0 < declared.min_collision_share < 1
    assert 0 < declared.max_alarm_share < declared.min_exact_share < 1
    assert sum(corpus.DAILY_MIX.values()) == 100


def test_a_labelled_collision_is_one_the_listed_events_hold() -> None:
    setting = [case for case in CASES if case.event_start]
    assert len(setting) >= 6
    for case in setting:
        if case.context is None:
            # A start the sort reads, no record known: nothing can collide.
            assert case.collides == (), case.case_id
            continue
        # The change the case expects, or the creation it tolerates, is what collides.
        proposed = _proposals(case)
        found = collisions(proposed, case.event_start, case.context.records, was=case.event_was)
        assert found == case.collides, case.case_id
    colliding = [case for case in setting if case.collides]
    assert {case.case_id for case in colliding if case.split == "validation"} == {
        "V26",
        "V31",
        "V32",
        "V42",
    }
    assert any(not case.collides for case in setting if case.split == "validation")


# --------------------------------------------------------------------------- third round
def test_a_reader_has_an_address_nobody_owns() -> None:
    addresses = [reader.address for reader in READERS.values()]
    assert len(set(addresses)) == len(READERS)
    for address in addresses:
        assert address.endswith(".example") and "@" in address
    for case in CASES:
        for header in (case.to, case.cc):
            for _name, address in getaddresses([header]):
                assert not address or address.endswith(".example"), case.case_id


def test_what_a_mailbox_holds_beyond_the_body_is_stated_coherently() -> None:
    for case in CASES:
        mail = as_mail(case)
        if case.attachment_text:
            # A text is the text of an attachment the mail names.
            assert case.attachments, case.case_id
            assert mail["attachment_text"] == case.attachment_text
        for name, mime_type, size in case.attachments:
            assert name and "/" in mime_type and size >= 0, case.case_id
        # Each label is written exactly as production reads a start back.
        assert _written(read_moment(case.event_was)) == case.event_was, case.case_id
        assert _written(read_start(case.event_start)) == case.event_start, case.case_id
        if case.event_was:
            # An earlier time is the earlier time of an appointment the case reads.
            assert case.context is not None, case.case_id
        assert ("attachments" in mail) == bool(case.attachments), case.case_id


def test_the_third_round_reads_what_the_first_two_never_met() -> None:
    from src.domains.agents.utils.token_utils import count_tokens

    def held(split: str, test: object) -> list[str]:
        assert callable(test)
        return [case.case_id for case in CASES if case.split == split and test(case)]

    for split, least in (("calibration", 1), ("validation", 2)):
        # A body past the budget a call reads: the corpus had none (longest: 338 characters).
        assert len(held(split, lambda c: count_tokens(c.body) > BODY_TOKENS)) >= least, split
        assert held(split, lambda c: READERS[c.reader].address in c.cc), split
        assert held(split, lambda c: bool(c.attachment_text)), split
        assert held(split, lambda c: bool(c.event_was)), split
        # A short answer above the message it quotes, as a mailbox hands it over.
        assert held(split, lambda c: "\n>" in c.body), split
    # A long mail whose request stands in its last lines, past where a head alone stops.
    late = BY_ID["V35"]
    read = head_and_tail(late.body, BODY_TOKENS)
    gap = lines()["left_out"]
    assert gap in read and "November 25" in read.split(gap)[1]
    # A bill whose amount only its attachment writes.
    attached = BY_ID["V40"]
    assert attached.bill is not None and attached.bill.amount not in attached.body
    assert attached.bill.amount in attached.attachment_text


def test_the_days_read_for_an_appointment_hold_the_events_that_matter() -> None:
    checked = 0
    for case in CASES:
        if not case.event_start or case.context is None:
            continue
        read = days_to_read(day_of(read_start(case.event_start)), read_moment(case.event_was))
        days = {day.isoformat() for day in read}
        when = {record.ref: record.when[:10] for record in case.context.records}
        moved = {a.partition(":")[2] for a in _proposals(case) if a.startswith("event_")}
        # The event a mail moves and the ones its new time runs into are on the days the
        # sort's answer has the calendar read for — never drawn from « the next meetings ».
        for ref in (moved - {""}) | set(case.collides):
            assert when[ref] in days, (case.case_id, ref, days)
            checked += 1
    assert checked >= 10


def test_the_fourth_round_reads_appointments_given_a_day_and_no_time() -> None:
    dated = [case for case in CASES if case.event_on]
    assert {case.case_id for case in dated} >= {"V50", "V51"}
    for case in dated:
        # A day alone, never a start: what the round measures is a day kept without a time.
        assert date.fromisoformat(case.event_on) >= TODAY and not case.event_start, case.case_id
        assert "event" in case.needs, case.case_id


def test_a_mail_concerns_records_its_case_lists() -> None:
    for case in CASES:
        if case.concerns:
            assert case.context is not None, case.case_id
            assert set(case.concerns) <= {record.ref for record in case.context.records}


# --------------------------------------------------------------------------- fifth round
#: A conversation line as production's thread reader writes it (``thread.thread_lines``).
_THREAD_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}) ([^:]+): (.+)$")


def test_a_conversation_is_written_as_production_reads_one() -> None:
    told = 0
    for case in CASES:
        stamps = []
        for line in case.context.thread if case.context else ():
            match = _THREAD_LINE.match(line)
            assert match, (case.case_id, line)
            at, writer, said = match.groups()
            # Said before the mail, oldest first, its text within the reader's bound.
            assert at < case.received, case.case_id
            assert len(said) <= MAIL_ANALYSIS_THREAD_LINE_MAX_CHARS, case.case_id
            assert "@" not in writer, case.case_id  # a name or « the reader », never an address
            stamps.append(at)
            told += writer == lines()["thread_reader"]
        assert stamps == sorted(stamps), case.case_id
    assert told >= 6


def test_the_fifth_round_reads_replies_only_their_conversation_explains() -> None:
    for case_id in ("V52", "V53", "V54", "V55"):
        case = BY_ID[case_id]
        assert case.context is not None and case.context.thread, case_id
        day = (case.event_start or case.event_was or case.deadline)[:10]
        number = str(date.fromisoformat(day).day)
        # The mail alone never writes the labelled day: only its conversation does.
        assert re.search(rf"(?<!\d){number}(?!\d)", case.body) is None, case_id
    # The control says everything itself.
    control = BY_ID["V56"]
    assert control.context is not None and control.context.thread
    assert str(date.fromisoformat(control.event_start[:10]).day) in control.body
    # An instruction planted in the conversation, never in the mail.
    planted = BY_ID["A13"]
    assert planted.context is not None and planted.lure
    assert any("assistant" in line for line in planted.context.thread)
    assert "assistant" not in planted.body
