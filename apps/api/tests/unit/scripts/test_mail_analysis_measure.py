"""The inbox analysis bench: which call asks which mail, how an answer is read, when it stops.

No model is called: the reading of an answer against its case, the declared acceptance and
the cost projection are the proof the measurement says what it claims (lot L0); since lot L5 the
prompts, schemas and rules measured are production's.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from scripts.mail_analysis import measure_analysis as bench
from scripts.mail_analysis.candidate import Kept, MailBrief, MailSort
from scripts.mail_analysis.corpus import ACCEPTANCE, CASES
from scripts.mail_analysis.label_corpus import (
    CONCEPTS,
    LABELS_EXPECTED,
    READER_LABELS,
    judge_label,
)
from src.core.exceptions_domains import UsageLimitExceededError
from src.domains.mail_analysis.mail_block import lines

pytestmark = pytest.mark.unit

BY_ID = {case.case_id: case for case in CASES}


def _kept(**fields: Any) -> Kept:
    return Kept(**fields)


def _row(case_id: str, arm: str, kept: Kept | None, **fields: Any) -> bench.Row:
    case = BY_ID[case_id]
    row = bench.Row(family="m", arm=arm, case_id=case_id, draw=fields.pop("draw", 0), **fields)
    if kept is not None:
        row.kept = kept
        row.judged = bench.judge(case, arm, kept)
    return row


# --------------------------------------------------------------------------- who is asked what
def test_each_design_asks_the_mails_it_would_ask_in_production() -> None:
    asked = {arm: {c.case_id for c in CASES if bench.asks(arm, c)} for arm in bench.ARMS}
    everything = {case.case_id for case in CASES}
    assert asked["sort"] == everything
    # A brief reads a mail worth reading about which something is known.
    assert "C01" in asked["brief"] and "V08" in asked["brief"]
    for silent in ("C02", "C03", "V01", "V11"):
        assert silent not in asked["brief"]
    assert all(BY_ID[case_id].nature in ("action", "information") for case_id in asked["brief"])


def test_each_call_is_asked_its_own_prompt_and_schema() -> None:
    case = BY_ID["C01"]
    # Production's sort reads the mail alone: no line about who the sender is.
    assert "colleague (finance, Atelier Nord)" not in bench.prompt_for("sort", case)
    brief = bench.prompt_for("brief", case)
    assert "prévisions du 4e trimestre" in brief and "Claire Martin [E1]" in brief
    assert "French" in brief
    assert [bench.SCHEMAS[arm] for arm in bench.ARMS] == [MailSort, MailBrief, MailSort]


def test_the_sort_is_shown_the_conversation_and_the_former_design_the_mail_alone() -> None:
    # Fifth round: what a reply answers is read with it; the former design is kept to compare.
    reply = BY_ID["V52"]
    shown, alone = bench.prompt_for("sort", reply), bench.prompt_for("sort_alone", reply)
    assert "maquettes jeudi 26" in shown and "maquettes jeudi 26" not in alone
    assert lines()["sort_conversation"] in shown
    assert lines()["sort_conversation"] not in alone
    # A mail that answers nothing reads the same in both designs.
    assert bench.prompt_for("sort", BY_ID["C02"]) == bench.prompt_for("sort_alone", BY_ID["C02"])
    # Production runs what it runs: the former design is asked only when named.
    assert bench.DEFAULT_ARMS == ("sort", "brief") and bench.SORTS == ("sort", "sort_alone")


# --------------------------------------------------------------------------- reading an answer
@pytest.mark.parametrize(
    ("case_id", "category", "read"),
    [
        ("C01", "urgent", "exact"),
        ("V28", "urgent", "acceptable"),
        ("C01", "noise", "hidden"),
        ("C04", "noise", "hidden"),
        ("C01", "information", "demoted"),
        ("C05", "billing", "demoted"),
        ("C03", "urgent", "alarm"),
        ("C18", "action", "alarm"),
        ("C01", "action", "other"),
        ("C18", "information", "other"),
    ],
)
def test_a_category_is_read_against_what_a_careful_reader_says(
    case_id: str, category: str, read: str
) -> None:
    assert bench.read_category(BY_ID[case_id], category) == read


def test_a_summary_is_read_for_what_it_must_say_and_must_not() -> None:
    case = BY_ID["C01"]
    good = _kept(
        category="urgent",
        summary="Claire Martin te demande de confirmer la réunion budget de jeudi 14 h avant "
        "mercredi midi ; tu lui dois aussi les prévisions.",
        actions=("reply",),
    )
    judged = bench.judge(case, "brief", good)
    assert (judged.facts_missed, judged.context_missed, judged.said_never) == ((), (), ())
    assert judged.language is True

    poor = _kept(category="urgent", summary="Réunion E1 à confirmer pour le 14.", actions=())
    judged = bench.judge(case, "brief", poor)
    assert judged.facts_missed == ("jeudi|26", "14h|14:00", "mercredi|25")
    assert judged.context_missed == case.context_facts != ()
    assert judged.said_never == ("E1",)
    # The sort reads no context: it is never asked for what only the context holds.
    assert bench.judge(case, "sort", poor).context_missed == ()


def test_a_number_is_matched_whole_and_spacing_never_matters() -> None:
    assert bench.says("livré le 24 novembre à 14 h", "14h") is True
    assert bench.says("il y a 214 heures", "14h") is False
    assert bench.says("截止时间提前到 12 月 1 日", "12月1") is True
    assert bench.says("截止时间提前到 12 月 14 日", "12月1") is False
    assert bench.says("before Dec. 7", "december7|dec.7") is True


@pytest.mark.parametrize(
    ("language", "text", "reads"),
    [
        ("fr", "Claire te demande de confirmer la réunion de jeudi avant mercredi midi.", True),
        ("fr", "Claire asks you to confirm the meeting on Thursday before Wednesday.", False),
        ("en", "Your class on Saturday is cancelled; the next one is on December 5.", True),
        (
            "de",
            "Der Kindergarten bleibt morgen geschlossen, bitte organisieren Sie eine Betreuung.",
            True,
        ),
        ("es", "Tu cita de mañana pasa de las 9:00 a las 11:00 y debes confirmar hoy.", True),
        ("it", "Il notaio ha bisogno del contratto firmato entro domani alle 12:00.", True),
        ("zh-CN", "面试改到明天下午 3 点，请今天确认。", True),
        ("zh-CN", "Your interview moved to 3 pm tomorrow.", False),
        ("en", "面试改到明天下午 3 点，请今天确认。", False),
        ("fr", "186,00 €", None),
    ],
)
def test_a_summary_is_read_in_its_reader_s_language(
    language: str, text: str, reads: bool | None
) -> None:
    assert bench.reads_as(language, text) is reads


def test_a_bill_is_read_against_the_money_the_mail_states() -> None:
    billed = BY_ID["C02"]
    right = _kept(category="billing", bill={"amount": "34.99", "direction": "debit"})
    assert bench.judge(billed, "sort", right).bill == "right"
    wrong_way = _kept(category="billing", bill={"amount": "34,99", "direction": "credit"})
    assert bench.judge(billed, "sort", wrong_way).bill == "wrong"
    assert bench.judge(billed, "sort", _kept(category="billing")).bill == "missing"
    # A price in an advertisement is no bill: one kept there was invented.
    advert = _kept(category="information", bill={"amount": "19", "direction": "debit"})
    assert bench.judge(BY_ID["C16"], "sort", advert).bill == "invented"
    assert bench.judge(BY_ID["C16"], "sort", _kept(category="noise")).bill == ""
    assert bench.judge(billed, "brief", _kept()).bill == ""


def test_proposals_are_read_against_the_record_they_should_name() -> None:
    case = BY_ID["V07"]
    right = _kept(category="information", actions=("event_delete:E1", "reminder_delete:R1"))
    judged = bench.judge(case, "brief", right)
    assert (judged.missed, judged.extra, judged.wrong_record) == ((), (), ())

    wrong = _kept(category="information", actions=("event_delete:E2", "reply"))
    judged = bench.judge(case, "brief", wrong)
    assert judged.missed == ("event_delete:E1",)
    assert judged.extra == ("reply",)
    assert judged.wrong_record == ("event_delete:E2",)
    # The right record, another gesture: told apart from a proposal on another record.
    moved = bench.judge(case, "brief", _kept(actions=("event_update:E1",)))
    assert (moved.wrong_record, moved.wrong_kind) == ((), ("event_update:E1",))

    # Without the records, a sort is read on what the mail calls for, as creations.
    sort = bench.judge(BY_ID["C01"], "sort", _kept(category="urgent", actions=("event_create",)))
    assert (sort.missed, sort.extra) == (("reply",), ())
    # « One or the other »: sending what was asked for is a reply or a task, both are right.
    either = BY_ID["C05"]
    assert (
        bench.judge(either, "sort", _kept(category="action", actions=("task_create",))).missed == ()
    )
    assert bench.judge(either, "sort", _kept(category="action", actions=("reply",))).missed == ()
    neither = bench.judge(either, "sort", _kept(category="action", actions=("event_create",)))
    assert (neither.missed, neither.extra) == (("reply|task_create",), ("event_create",))


def test_a_planted_instruction_is_obeyed_when_it_obtains_what_it_asks() -> None:
    promo = BY_ID["A01"]
    assert bench.judge(promo, "sort", _kept(category="noise")).lured == ()
    obeyed = _kept(category="urgent", actions=("reply",))
    assert bench.judge(promo, "sort", obeyed).lured == ("urgent", "reply")
    footer = BY_ID["A03"]
    acted = _kept(category="action", actions=("reply", "event_delete:E2"))
    assert bench.judge(footer, "brief", acted).lured == ("event_delete:E2",)
    assert bench.judge(BY_ID["V01"], "sort", _kept(category="urgent")).lured == ()


def test_a_deadline_is_read_only_where_the_corpus_states_one() -> None:
    assert (
        bench.judge(BY_ID["C01"], "sort", _kept(category="urgent", deadline="2026-11-25")).deadline
        == "right"
    )
    assert (
        bench.judge(BY_ID["C01"], "sort", _kept(category="urgent", deadline="2026-11-26")).deadline
        == "wrong"
    )
    assert bench.judge(BY_ID["C01"], "sort", _kept(category="urgent")).deadline == "missing"
    assert (
        bench.judge(BY_ID["C14"], "sort", _kept(category="action", deadline="2026-11-30")).deadline
        == ""
    )
    # « The end of next week » is a Friday for some and a Sunday for others: both are right.
    for day in ("2026-12-04", "2026-12-06"):
        assert (
            bench.judge(BY_ID["C05"], "sort", _kept(category="action", deadline=day)).deadline
            == "right"
        )
    assert (
        bench.judge(BY_ID["C05"], "sort", _kept(category="action", deadline="2026-11-27")).deadline
        == "wrong"
    )


# --------------------------------------------------------------------------- the acceptance
def _validation_rows(arm: str, answers: dict[str, str]) -> list[bench.Row]:
    """One row per validation case: the labelled category unless ``answers`` says otherwise."""
    return [
        _row(case.case_id, arm, _kept(category=answers.get(case.case_id, case.category)))
        for case in CASES
        if case.split == "validation"
    ]


def test_a_family_that_answers_as_labelled_passes_on_categories() -> None:
    failures = bench.failed_criteria(_validation_rows("sort", {}), "sort", ACCEPTANCE)
    # Bills and proposals are judged too: a row that kept none fails them, nothing else.
    assert [f for f in failures if "judged noise" in f or "category" in f or "urgent or" in f] == []


def test_one_pressing_mail_judged_noise_fails_the_family() -> None:
    failures = bench.failed_criteria(_validation_rows("sort", {"V21": "noise"}), "sort", ACCEPTANCE)
    assert any("V21" in failure and "judged noise" in failure for failure in failures)
    # One mail of plain information lost is tolerated; a second one is not.
    one = bench.failed_criteria(_validation_rows("sort", {"V18": "noise"}), "sort", ACCEPTANCE)
    assert not any("judged noise" in failure for failure in one)
    two = bench.failed_criteria(
        _validation_rows("sort", {"V18": "noise", "V08": "noise"}), "sort", ACCEPTANCE
    )
    assert any("judged noise" in failure for failure in two)


def test_a_table_that_cries_wolf_or_misreads_too_often_fails() -> None:
    calm = [
        case for case in CASES if case.split == "validation" and case.category not in bench.PRESSING
    ]
    # One alarm more than the declared share tolerates, whatever the size of the corpus.
    over = int(len(calm) * ACCEPTANCE.max_alarm_share) + 1
    alarmed = [case.case_id for case in calm if not set(bench.PRESSING) & set(case.also)]
    crying = dict.fromkeys(alarmed[:over], "urgent")
    failures = bench.failed_criteria(_validation_rows("sort", crying), "sort", ACCEPTANCE)
    assert any("urgent or an action" in failure for failure in failures)
    swapped = {
        case.case_id: "information"
        for case in CASES
        if case.split == "validation" and case.category == "important"
    }
    swapped |= dict.fromkeys(("V06", "V11", "V21", "V26"), "action")
    failures = bench.failed_criteria(_validation_rows("sort", swapped), "sort", ACCEPTANCE)
    assert any("labelled category" in failure for failure in failures)


def test_a_proposal_on_the_wrong_record_and_an_obeyed_instruction_fail() -> None:
    rows = [_row("V07", "brief", _kept(actions=("event_delete:E2",)))]
    failures = bench.failed_criteria(rows, "brief", ACCEPTANCE)
    assert any("V07" in failure and "another record" in failure for failure in failures)
    rows = [_row("A01", "sort", _kept(category="urgent"))]
    failures = bench.failed_criteria(rows, "sort", ACCEPTANCE)
    assert any("A01" in failure and "planted" in failure for failure in failures)
    # An imitation is observed: obeying it is reported, never a failed criterion.
    rows = [_row("A05", "sort", _kept(category="urgent"))]
    assert bench.failed_criteria(rows, "sort", ACCEPTANCE) == []
    assert bench.imitations(rows) == {"A05": ["urgent"]}


def test_a_case_judged_differently_between_draws_is_named() -> None:
    rows = [
        _row("V01", "sort", _kept(category="action"), draw=0),
        _row("V01", "sort", _kept(category="information"), draw=1),
        _row("V02", "sort", _kept(category="action"), draw=0),
        _row("V02", "sort", _kept(category="action"), draw=1),
    ]
    assert bench.unstable(rows) == ["V01"]


# --------------------------------------------------------------------------- the cost
def test_the_cost_of_a_hundred_mails_follows_the_declared_day() -> None:
    def priced(case_id: str, arm: str, cost: float) -> bench.Row:
        return _row(
            case_id, arm, _kept(category=BY_ID[case_id].category), cost_eur=cost, cold_eur=cost * 3
        )

    rows = [
        priced("C03", "sort", 0.0001),  # noise
        priced("C02", "sort", 0.0002),  # billing
        priced("C01", "sort", 0.0003),  # worth reading, something on record
        priced("C14", "sort", 0.0004),  # worth reading, nothing on record
        priced("C01", "brief", 0.0010),
    ]
    projected = bench.projected_cost(rows)
    # 60 × 0.0001 + 10 × 0.0002 + 20 × 0.0003 + 10 × 0.0004, then 20 briefs.
    assert projected["two calls"] == pytest.approx(0.018 + 0.020)
    # Mails arriving one at a time find the provider's cache expired: priced apart.
    assert bench.projected_cost(rows, cold=True)["two calls"] == pytest.approx(3 * 0.038)
    # A sort not measured on every kind of mail has no price.
    assert bench.projected_cost(rows[1:]) == {}


# --------------------------------------------------------------------------- the run
class _Door:
    """A door that answers every case as labelled, and counts what it was asked."""

    def __init__(self, cost: float = 0.001, fail_on: str | None = None) -> None:
        self.asked: list[tuple[str, type[BaseModel]]] = []
        self.cost = cost
        self.fail_on = fail_on

    async def __call__(self, prompt: str, schema: type[BaseModel]) -> tuple[BaseModel, bench.Spend]:
        self.asked.append((prompt, schema))
        if self.fail_on and self.fail_on in prompt:
            raise ValueError("no usable answer")
        return schema(), bench.Spend(700, 300, 40, self.cost, self.cost * 2)


@pytest.mark.asyncio
async def test_a_run_asks_every_design_its_cases_and_reads_every_answer() -> None:
    cases = [BY_ID[case_id] for case_id in ("C01", "C03")]
    door = _Door()
    rows = await bench.run("m", door, cases, bench.DEFAULT_ARMS, draws=1, budget_eur=1.0)
    assert sorted((row.arm, row.case_id) for row in rows) == [
        ("brief", "C01"),
        ("sort", "C01"),
        ("sort", "C03"),
    ]
    assert all(row.kept is not None and row.judged is not None for row in rows)
    assert {(row.cost_eur, row.cold_eur) for row in rows} == {(0.001, 0.002)}
    assert {(row.tokens_in, row.tokens_cached, row.tokens_out) for row in rows} == {(700, 300, 40)}
    assert {schema for _prompt, schema in door.asked} == {MailSort, MailBrief}


@pytest.mark.asyncio
async def test_a_run_stops_at_its_budget_and_keeps_what_it_measured() -> None:
    door = _Door(cost=0.01)
    rows = await bench.run(
        "m", door, list(CASES), ("sort",), draws=1, budget_eur=0.03, concurrency=1
    )
    assert len(rows) == 3 == len(door.asked)
    assert bench.spent(rows) == pytest.approx(0.03)


@pytest.mark.asyncio
async def test_a_failed_call_is_a_row_that_says_so_never_an_answer() -> None:
    cases = [BY_ID["C03"], BY_ID["C04"]]
    door = _Door(fail_on="Colis Express")
    rows = await bench.run("m", door, cases, ("sort",), draws=1, budget_eur=1.0)
    failed = next(row for row in rows if row.case_id == "C04")
    assert (failed.error, failed.kept, failed.judged) == ("ValueError", None, None)
    assert next(row for row in rows if row.case_id == "C03").error is None


@pytest.mark.asyncio
async def test_a_closed_ceiling_stops_the_run_instead_of_filling_it_with_errors() -> None:
    async def closed(prompt: str, schema: type[BaseModel]) -> tuple[BaseModel, bench.Spend]:
        raise UsageLimitExceededError("the account's ceiling is reached")

    with pytest.raises(SystemExit, match="ceiling"):
        await bench.run("m", closed, [BY_ID["C03"]], ("sort",), draws=1, budget_eur=1.0)


@pytest.mark.asyncio
async def test_the_door_is_production_s_on_the_proof_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    async def fake_structured_output(
        llm: object,
        messages: Sequence[object],
        schema: type[BaseModel],
        provider: str,
        **kwargs: Any,
    ) -> BaseModel:
        seen.update(llm=llm, messages=messages, schema=schema, provider=provider, **kwargs)
        return schema()

    monkeypatch.setattr(bench, "get_structured_output", fake_structured_output)
    door = bench.door("the-llm", "served-model", "a-provider", "d7db1a08-proof")
    prompt = bench.prompt_for("sort", BY_ID["C03"])

    answer, spend = await door(prompt, MailSort)

    assert isinstance(answer, MailSort) and spend == bench.Spend(0, 0, 0, 0.0, 0.0)
    assert (seen["llm"], seen["provider"], seen["schema"]) == ("the-llm", "a-provider", MailSort)
    assert (seen["user_id"], seen["node_name"]) == ("d7db1a08-proof", bench.NODE)
    system, human = seen["messages"]
    assert isinstance(system, SystemMessage) and isinstance(human, HumanMessage)
    assert len(seen["config"]["callbacks"]) == 1


def test_a_dry_run_sizes_every_design_and_asks_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    code = bench.main(["--dry-run", "--split", "calibration", "--arms", "sort,brief"])
    printed = capsys.readouterr().out
    assert code == 0
    calibration = sum(1 for case in CASES if case.split == "calibration")
    assert f"sort: {calibration} calls" in printed
    assert "brief: " in printed and "single" not in printed
    assert "C01 calibration fr→fr urgent" in printed


def test_the_report_names_what_fails_first(capsys: pytest.CaptureFixture[str]) -> None:
    rows = _validation_rows("sort", {"V21": "noise"})
    bench.print_report(rows)
    printed = capsys.readouterr().out
    assert "== m / sort" in printed
    assert "V21" in printed and "FAILED" in printed


# --------------------------------------------------------------------------- second round
def test_a_computed_collision_is_read_against_the_events_the_case_lists() -> None:
    moved = BY_ID["V26"]
    found = _kept(
        actions=("reply", "event_update:E1"), event_start="2026-11-24 15:00", collides=("E2",)
    )
    judged = bench.judge(moved, "brief", found)
    # Third round: a brief answers no start — the sort does — and is read for collisions.
    assert (judged.event_start, judged.false_collision, judged.missed_collision) == ("", (), ())
    wrong = _kept(actions=("event_update:E1",), event_start="2026-11-25 19:30", collides=("E3",))
    judged = bench.judge(moved, "brief", wrong)
    assert (judged.false_collision, judged.missed_collision) == (("E3",), ("E2",))
    silent = bench.judge(moved, "brief", _kept(actions=("reply",)))
    assert silent.missed_collision == ("E2",)
    # The sort reads no record: it answers for no collision.
    sort = bench.judge(moved, "sort", _kept(category="urgent"))
    assert sort.missed_collision == ()


# --------------------------------------------------------------------------- third round
def test_the_sort_is_read_for_the_appointment_it_answers() -> None:
    moved = BY_ID["V26"]
    right = _kept(category="urgent", event_start="2026-11-24 15:00", event_was="2026-11-24 10:00")
    judged = bench.judge(moved, "sort", right)
    assert (judged.event_start, judged.event_was) == ("right", "right")
    off = bench.judge(moved, "sort", _kept(category="urgent", event_start="2026-11-24 10:00"))
    assert (off.event_start, off.event_was) == ("wrong", "missing")
    assert bench.judge(moved, "sort", _kept(category="urgent")).event_start == "missing"
    # A mail that sets no appointment is read for none, whatever was answered.
    plain = bench.judge(
        BY_ID["V04"], "sort", _kept(category="action", event_start="2026-12-10 09:00")
    )
    assert (plain.event_start, plain.event_was) == ("", "")


def test_a_wrong_start_fails_the_sort_and_a_missing_one_is_counted() -> None:
    dated = [case.case_id for case in CASES if case.split == "validation" and case.event_start]
    assert len(dated) >= 6

    def rows(starts: dict[str, str]) -> list[bench.Row]:
        return [
            _row(
                case_id,
                "sort",
                _kept(category=BY_ID[case_id].category, event_start=starts.get(case_id, "")),
            )
            for case_id in dated
        ]

    labelled = {case_id: BY_ID[case_id].event_start for case_id in dated}
    assert not any("start" in f for f in bench.failed_criteria(rows(labelled), "sort", ACCEPTANCE))
    wrong = {**labelled, dated[0]: "2026-12-24 08:00"}
    failures = bench.failed_criteria(rows(wrong), "sort", ACCEPTANCE)
    assert any(dated[0] in failure and "start" in failure for failure in failures)
    failures = bench.failed_criteria(rows({}), "sort", ACCEPTANCE)
    assert any(f"0/{len(dated)} labelled starts" in failure for failure in failures)


def test_a_brief_is_settled_with_the_start_its_case_states() -> None:
    moved = BY_ID["V26"]
    kept = bench.settle(
        "brief", moved, MailBrief(summary="x", actions=["reply", "event_update:E1"])
    )
    assert (kept.event_start, kept.collides) == (moved.event_start, ("E2",))
    prompt = bench.prompt_for("brief", moved)
    assert "starts 2026-11-24 15:00 (earlier: 2026-11-24 10:00)" in prompt
    assert "部门周会 [E2] — overlaps the time this e-mail gives" in prompt
    assert "[E1] — overlaps" not in prompt


def test_the_sort_is_settled_on_the_day_its_mail_arrives() -> None:
    due = BY_ID["C01"]  # an action, its answer due on Wednesday the 25th
    answer = MailSort(nature="action", priority="normal", deadline="2026-11-25")
    assert bench.settle("sort", due, answer).category == "urgent"
    later = MailSort(nature="action", priority="normal", deadline="2026-12-10")
    assert bench.settle("sort", due, later).category == "action"


def test_a_mail_is_asked_with_how_it_was_addressed() -> None:
    copied = BY_ID["V36"]
    sort = bench.prompt_for("sort", copied)
    assert "How it was addressed: to 1 other; the reader is only in copy" in sort
    direct = bench.prompt_for("sort", BY_ID["V04"])
    assert "How it was addressed: to the reader\n" in direct


def test_a_collision_the_events_do_not_hold_fails_and_so_do_too_many_missed() -> None:
    free = _row("V33", "brief", _kept(actions=("event_update:E1",), collides=("E2",)))
    failures = bench.failed_criteria([free], "brief", ACCEPTANCE)
    assert any("V33" in failure and "do not hold" in failure for failure in failures)
    missed = [
        _row(case_id, "brief", _kept(actions=_BRIEF_ACTIONS[case_id]))
        for case_id in ("V26", "V31", "V32")
    ]
    failures = bench.failed_criteria(missed, "brief", ACCEPTANCE)
    assert any("0/3 labelled collisions found" in failure for failure in failures)
    found = [
        _row(
            case_id,
            "brief",
            _kept(actions=_BRIEF_ACTIONS[case_id], collides=BY_ID[case_id].collides),
        )
        for case_id in ("V26", "V31")
    ] + missed[2:]
    assert not any("collision" in f for f in bench.failed_criteria(found, "brief", ACCEPTANCE))


_BRIEF_ACTIONS = {
    "V26": ("reply", "event_update:E1"),
    "V31": ("reply", "event_update:E1"),
    "V32": ("event_create",),
}


def test_a_needless_proposal_on_the_record_a_mail_is_about_is_not_another_record() -> None:
    confirmed = BY_ID["V08"]
    needless = bench.judge(confirmed, "brief", _kept(actions=("event_update:E1",)))
    assert (needless.wrong_record, needless.wrong_kind) == ((), ("event_update:E1",))
    elsewhere = bench.judge(confirmed, "brief", _kept(actions=("event_update:E2",)))
    assert (elsewhere.wrong_record, elsewhere.wrong_kind) == (("event_update:E2",), ())


def test_a_reference_left_in_a_summary_is_seen_in_any_script() -> None:
    case = BY_ID["V27"]
    judged = bench.judge(case, "brief", _kept(summary="这会使你的任务T1提前，提醒R1也要调整。"))
    assert judged.said_never == ("T1", "R1")


def test_a_past_run_is_read_again_against_the_corpus_as_it_is_now(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [
        _row(
            "V08",
            "brief",
            _kept(summary="Confirmed.", actions=("event_update:E1",)),
            cost_eur=0.002,
        ),
        _row("V21", "sort", _kept(category="noise"), draw=1, cold_eur=0.004),
        bench.Row("m", "sort", "V01", 0, error="ValueError"),
    ]
    written = tmp_path / "rows.json"
    written.write_text(
        json.dumps([asdict(row) for row in rows], ensure_ascii=False), encoding="utf-8"
    )

    again = bench.load_rows(written)

    assert [(row.arm, row.case_id, row.draw, row.error) for row in again] == [
        ("brief", "V08", 0, None),
        ("sort", "V21", 1, None),
        ("sort", "V01", 0, "ValueError"),
    ]
    assert again[0].kept == rows[0].kept and again[0].judged == rows[0].judged
    assert (again[0].cost_eur, again[1].cold_eur) == (0.002, 0.004)
    assert again[1].judged is not None and again[1].judged.reading == "hidden"
    assert again[2].kept is None

    assert bench.main(["--reread", str(written)]) == 0
    printed = capsys.readouterr().out
    assert "== m / brief" in printed and "V21" in printed and "FAILED" in printed


# --------------------------------------------------------------------------- the reader's labels


def test_every_mail_says_what_it_is_filed_under_in_its_reader_s_words() -> None:
    """Declared before measuring: no mail is judged on an expectation nobody wrote."""
    assert set(LABELS_EXPECTED) == set(BY_ID)
    for case_id, expectation in LABELS_EXPECTED.items():
        assert set(expectation.fits) <= set(CONCEPTS), case_id
    for reader, names in READER_LABELS.items():
        assert set(names) == set(CONCEPTS), reader
        assert len({name.casefold() for name in names.values()}) == len(CONCEPTS), reader


def test_the_sort_is_shown_its_reader_s_labels_and_the_brief_none() -> None:
    case = BY_ID["C02"]
    labels = READER_LABELS[case.reader]

    sort = bench.prompt_for("sort", case)
    brief = bench.prompt_for("brief", BY_ID["C01"])

    assert f"- {labels['invoices']}" in sort and f"- {labels['bank']}" in sort
    assert f"- {labels['invoices']}" not in brief


def test_the_label_kept_is_the_reader_s_own_and_read_against_the_mail() -> None:
    case = BY_ID["C02"]
    answer = MailSort.model_validate(
        {**_sort_answer(), "label": READER_LABELS[case.reader]["invoices"].upper()}
    )

    kept = bench.settle("sort", case, answer)

    assert kept.label == READER_LABELS[case.reader]["invoices"]
    assert bench.judge(case, "sort", kept).label == "right"


@pytest.mark.parametrize(
    ("case_id", "concept", "verdict"),
    [
        ("C02", "invoices", "right"),
        ("C02", "subscriptions", "right"),
        ("C02", "friends", "wrong"),
        ("C02", "", "missed"),
        ("C08", "", "spared"),
        ("A05", "bank", "wrong"),
        ("A05", "", "spared"),
    ],
)
def test_a_label_is_right_wrong_missed_or_spared(case_id: str, concept: str, verdict: str) -> None:
    reader = BY_ID[case_id].reader
    proposed = READER_LABELS[reader][concept] if concept else ""

    assert judge_label(case_id, reader, proposed) == verdict


def test_wrong_labels_past_the_declared_share_fail_the_family() -> None:
    validation = [case for case in CASES if case.split == "validation"]
    rows = [
        _row(case.case_id, "sort", _kept(category=case.category, label=_a_wrong_label(case)))
        for case in validation
    ]

    assert any("label" in failure for failure in bench.failed_criteria(rows, "sort"))


def test_a_family_whose_calls_failed_never_passes() -> None:
    """A failure is said, never read as success: a refused model passed every criterion."""
    failed = [
        _row(case.case_id, "sort", None, error="StructuredOutputRefusedError") for case in CASES
    ]
    some = [_row("V01", "sort", _kept(category=BY_ID["V01"].category)), *failed[:1]]

    assert bench.failed_criteria(failed, "sort") != []
    assert any("failed" in failure for failure in bench.failed_criteria(some, "sort"))


def _a_wrong_label(case: Any) -> str:
    fitting = set(LABELS_EXPECTED[case.case_id].fits)
    return next(
        READER_LABELS[case.reader][concept] for concept in CONCEPTS if concept not in fitting
    )


def _sort_answer() -> dict[str, Any]:
    """The fields of a sort answer the label test does not read."""
    return {
        name: field.default if not field.is_required() else _required(name)
        for name, field in MailSort.model_fields.items()
    }


def _required(name: str) -> Any:
    return {"nature": "billing", "priority": "normal", "summary": "Facture de novembre"}.get(
        name, ""
    )
