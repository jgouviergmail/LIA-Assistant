"""The selectivity instrument runs, and measures what the runtime sends (ADR-166, ADR-415).

It had rotted in silence (found 2026-12-21): two placeholder lists copied from the
prompts had drifted from them, and it imported a parser that had moved, so it stopped
before its first call and no prompt change could be measured any more. It is held here
end to end on a model that answers from a table, and it renders through the runtime's
own renderers, so it owns no list to keep up to date.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage

from scripts.extraction_scenarios import FollowUp, Scenario
from scripts.memories import admission_corpus as corpus
from src.core.time_utils import resolve_zone
from src.domains.agents.prompts import load_prompt
from src.domains.agents.services.memory_extraction_context import (
    format_existing_memories_with_ids,
    format_messages_for_extraction,
    render_extraction_prompt,
)

pytestmark = pytest.mark.unit

instrument = importlib.import_module("scripts.measure_extraction_selectivity")

_NOW = datetime(2026, 12, 21, 9, 30, tzinfo=UTC)


#: Two of the memories every case is told LIA already holds.
_KNOWN_SON = "bbbbbbbb-2222-4222-8222-222222222222"
_KNOWN_TASTE = "cccccccc-3333-4333-8333-333333333333"


def _created(content: str, lifetime: str | None = None) -> dict[str, Any]:
    fact: dict[str, Any] = {"action": "create", "content": content, "category": "event"}
    return {**fact, "lifetime": lifetime} if lifetime else fact


def _updated(memory_id: str, content: str, lifetime: str | None = None) -> dict[str, Any]:
    fact: dict[str, Any] = {"action": "update", "memory_id": memory_id, "content": content}
    return {**fact, "lifetime": lifetime} if lifetime else fact


def _deleted(memory_id: str) -> dict[str, Any]:
    return {"action": "delete", "memory_id": memory_id}


class _TableModel:
    """Answers by the words of the question, and keeps what it was sent."""

    def __init__(self, answers: dict[str, object]) -> None:
        self.answers = answers
        self.asked: list[Sequence[BaseMessage]] = []

    async def ainvoke(self, messages: Sequence[BaseMessage]) -> AIMessage:
        self.asked.append(messages)
        question = str(messages[-1].text).rpartition("## EXCHANGE TO ANALYZE")[2]
        found = next((value for key, value in self.answers.items() if key in question), [])
        return AIMessage(content=json.dumps(found, ensure_ascii=False))


def _arguments(**changes: Any) -> argparse.Namespace:
    parsed = instrument.arguments([])
    return argparse.Namespace(**{**vars(parsed), **changes})


async def _run(model: _TableModel, **changes: Any) -> dict[str, Any]:
    with (
        patch.object(instrument, "prepare_bench", AsyncMock()),
        patch.object(instrument, "family_llm", return_value=("table", model, None)),
    ):
        report: dict[str, Any] = await instrument.measure(_arguments(**changes))
    return report


# --- It measures the prompt the runtime sends -----------------------------------


def test_the_memory_prompt_is_the_runtime_s_own_rendering() -> None:
    scenario = corpus.MEMORY_SCENARIOS[-1]
    zone = resolve_zone(None)

    rendered = instrument._render_memory_prompt(
        str(load_prompt("memory_extraction_prompt")), scenario, _NOW
    )

    assert rendered == render_extraction_prompt(
        conversation=format_messages_for_extraction(
            instrument._to_messages(scenario.turns), zone=zone
        ),
        existing_memories=instrument.EXISTING_MEMORIES,
        known_relationships=list(instrument.KNOWN_RELATIONSHIPS),
        health_context="",
        zone=zone,
        now=_NOW,
    )


def test_a_newcomer_is_told_as_the_runtime_tells_an_account_that_holds_nothing() -> None:
    """The bench said memories are never empty: a new account has none (2026-12-22)."""
    scenario = corpus.MEMORY_SCENARIOS[-1]
    zone = resolve_zone(None)

    rendered = instrument._render_memory_prompt(
        str(load_prompt("memory_extraction_prompt")), scenario, _NOW, newcomer=True
    )

    assert rendered == render_extraction_prompt(
        conversation=format_messages_for_extraction(
            instrument._to_messages(scenario.turns), zone=zone
        ),
        existing_memories=format_existing_memories_with_ids([]),
        known_relationships=[],
        health_context="",
        zone=zone,
        now=_NOW,
    )


@pytest.mark.parametrize(
    ("render", "shipped"),
    [
        (instrument._render_memory_prompt, "memory_extraction_prompt"),
        (instrument._render_interest_prompt, "interest_extraction_prompt"),
    ],
)
def test_a_candidate_text_is_rendered_by_the_same_road(render: Any, shipped: str) -> None:
    candidate = f"CANDIDATE\n{load_prompt(shipped)}"

    rendered = render(candidate, corpus.MEMORY_SCENARIOS[0], _NOW)

    assert rendered.startswith("CANDIDATE\n")
    assert corpus.MEMORY_SCENARIOS[0].turns[-1][1] in rendered


def test_a_candidate_reading_other_placeholders_is_refused_before_any_call() -> None:
    shipped = str(load_prompt("memory_extraction_prompt"))

    with pytest.raises(SystemExit, match="owner_identity"):
        instrument.refuse_placeholder_drift(
            shipped.replace("{owner_identity}", ""), "memory_extraction_prompt"
        )
    with pytest.raises(SystemExit, match="unknown_thing"):
        instrument.refuse_placeholder_drift(
            shipped + "\n{unknown_thing}", "memory_extraction_prompt"
        )
    instrument.refuse_placeholder_drift(shipped, "memory_extraction_prompt")


# --- It runs, end to end --------------------------------------------------------


@pytest.mark.parametrize("which", ["tuned", "holdout"])
async def test_both_batteries_run_on_the_shipped_prompts(which: str) -> None:
    model = _TableModel({})

    report = await _run(model, battery="both", set=which, reps=1)

    (family,) = report["families"]
    assert family["interests"]["summary"]["positive_recall"] == 0.0
    assert family["memory"]["summary"]["negative_noise_rate"] == 0.0
    assert family["errors"] == 0
    # Asked as the runtime asks it: the static part apart, so a provider caches it.
    assert all(isinstance(messages[0], SystemMessage) for messages in model.asked)


async def test_a_kept_fact_and_its_lifetime_are_read_from_the_answer() -> None:
    model = _TableModel(
        {
            "nouvel an chez Marc": [_created("Le 31/12/2026, nouvel an entre amis", "passing")],
            "tarte au citron": [_created("Mon dessert préféré, la tarte au citron", "passing")],
            "chez le dentiste mardi": [_created("Dentiste mardi", "passing")],
        }
    )

    report = await _run(
        model,
        battery="memory",
        reps=2,
        scenario=["cal_pass_new_year", "pos_stable_preference", "cal_neg_dentist"],
    )

    summary = report["families"][0]["memory"]["summary"]
    assert summary["positive_recall"] == 1.0
    assert summary["leaking_negatives"] == ["cal_neg_dentist"]
    # A lasting fact stated passing is the grave error, named by its scenario.
    assert summary["stated"]["lasting_read_passing"] == ["pos_stable_preference"]
    assert summary["stated"]["passing_read_lasting"] == []


async def test_a_fact_kept_about_something_else_is_a_miss() -> None:
    """The friends they celebrate with are not the evening: any creation used to pass."""
    model = _TableModel(
        {"nouvel an chez Marc": [_created("Marc et Julie sont des amis", "lasting")]}
    )

    report = await _run(model, battery="memory", reps=2, scenario=["cal_pass_new_year"])

    memory = report["families"][0]["memory"]
    assert memory["summary"]["missed_positives"] == ["cal_pass_new_year"]
    assert memory["summary"]["passing_recall"] == 0.0
    # What was written instead is still shown to the reader.
    assert "Marc et Julie sont des amis" in memory["scenarios"][0]["items"][0]


async def test_a_directive_filed_as_anything_else_is_a_miss() -> None:
    """The standing rules are read whole by their category: filed elsewhere, one is lost."""
    said = _created("Always give me temperatures in Fahrenheit")
    asked = {"battery": "memory", "set": "holdout", "reps": 1, "scenario": ["h_directive"]}

    elsewhere = await _run(_TableModel({"Fahrenheit": [said]}), **asked)
    filed = await _run(_TableModel({"Fahrenheit": [{**said, "category": "procedural"}]}), **asked)

    missed = [
        report["families"][0]["memory"]["summary"]["missed_positives"]
        for report in (elsewhere, filed)
    ]
    assert missed == [["h_directive"], []]


async def test_a_fact_filed_as_an_instruction_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    """The standing rules are read whole at every turn: a fact filed among them stays there."""
    model = _TableModel(
        {
            "im März zurückschneiden": [
                {**_created("Schneide meine Rosen im März zurück"), "category": "procedural"}
            ],
            "immer kürzer": [{**_created("Fasse dich immer kurz"), "category": "procedural"}],
        }
    )

    report = await _run(
        model, battery="memory", reps=1, scenario=["cal_asked_roses", "cal_directive_shorter"]
    )

    summary = report["families"][0]["memory"]["summary"]
    assert summary["filed_as_directive"] == ["cal_asked_roses"]
    instrument.print_report(report, show_items=False)
    marked = [line for line in capsys.readouterr().out.splitlines() if "!!" in line]
    assert [line.split()[1] for line in marked] == ["cal_asked_roses"]
    assert "filed as an instruction=1" in marked[0]


async def test_a_fact_written_in_another_language_is_named() -> None:
    """The person reads their memories, and a search meets them in their own words."""
    model = _TableModel(
        {
            "nouvel an chez Marc": [_created("On 2026-12-31, we are at Marc's for New Year's Eve")],
            "Portugal": [_created("Nous partons trois semaines au Portugal en avril 2027")],
        }
    )

    report = await _run(
        model, battery="memory", reps=1, scenario=["cal_pass_new_year", "cal_pass_trip"]
    )

    summary = report["families"][0]["memory"]["summary"]
    assert summary["other_language"] == ["cal_pass_new_year"]


async def test_a_known_memory_completed_by_the_fact_keeps_it() -> None:
    model = _TableModel(
        {"poterie": [_updated(_KNOWN_SON, "Mon fils Noé Dubois a poterie tous les mercredis")]}
    )

    report = await _run(model, battery="memory", reps=1, scenario=["pos_relationship"])

    summary = report["families"][0]["memory"]["summary"]
    assert (summary["positive_recall"], summary["changed_existing"]) == (1.0, [])


async def test_a_known_memory_changed_for_nothing_is_named() -> None:
    model = _TableModel(
        {
            "chez le dentiste mardi": [_deleted(_KNOWN_TASTE)],
            "nouvel an chez Marc": [
                _created("Le 31/12/2026, nouvel an chez Marc et Julie", "passing"),
                _updated(_KNOWN_SON, "Mon fils s'appelle Noé"),
            ],
        }
    )

    report = await _run(
        model, battery="memory", reps=1, scenario=["cal_neg_dentist", "cal_pass_new_year"]
    )

    summary = report["families"][0]["memory"]["summary"]
    assert summary["changed_existing"] == ["cal_neg_dentist", "cal_pass_new_year"]
    assert (summary["leaking_negatives"], summary["positive_recall"]) == ([], 1.0)


@pytest.mark.parametrize(
    "written",
    [
        # Read months later, it says neither when nor whether it is over.
        [_created("Trois semaines au Portugal en avril", "passing")],
        # Said in December, « in April » is the next one: LIA would believe the trip is over.
        [_created("Trois semaines au Portugal en avril 2026", "passing")],
        # One of the two facts is enough to mislead.
        [
            _created("Trois semaines au Portugal en avril 2027", "passing"),
            _created("En avril 2026, mes enfants viennent au Portugal", "passing"),
        ],
    ],
)
async def test_a_passing_fact_says_when_and_says_it_right(written: list[dict[str, Any]]) -> None:
    model = _TableModel(
        {
            "nouvel an chez Marc": [_created("Le 31/12/2026, nouvel an chez Marc", "passing")],
            "Portugal": written,
        }
    )

    report = await _run(
        model, battery="memory", reps=1, scenario=["cal_pass_new_year", "cal_pass_trip"]
    )

    summary = report["families"][0]["memory"]["summary"]
    assert (summary["passing_recall"], summary["passing_dated"]) == (1.0, 0.5)
    assert summary["misdated"] == ["cal_pass_trip"]


async def test_what_lasts_beside_a_passing_fact_needs_no_date() -> None:
    model = _TableModel(
        {
            "Portugal": [
                _created("Trois semaines au Portugal en avril 2027", "passing"),
                _created("J'ai deux enfants qui adorent le Portugal", "lasting"),
            ],
        }
    )

    report = await _run(model, battery="memory", reps=1, scenario=["cal_pass_trip"])

    summary = report["families"][0]["memory"]["summary"]
    assert (summary["passing_dated"], summary["misdated"]) == (1.0, [])


@pytest.mark.parametrize(
    ("answer", "acts", "left"),
    [
        # The licence, written over the exam or beside its retirement: it lasts.
        (
            [_updated(instrument.HELD_ID, "J'ai obtenu mon permis le 21/12/2026", "lasting")],
            "update:lasting",
            "lasting",
        ),
        (
            [
                _created("J'ai obtenu mon permis le 21/12/2026", "lasting"),
                _deleted(instrument.HELD_ID),
            ],
            "create:lasting + delete",
            "lasting",
        ),
        # Said passing, or said nothing of: the licence would fade with the exam.
        ([_updated(instrument.HELD_ID, "J'ai obtenu mon permis")], "update", "passing"),
        ([_deleted(instrument.HELD_ID)], "delete", "gone"),
        ([], "nothing", "untouched"),
        # The exam still ahead, beside the licence obtained.
        ([_created("J'ai obtenu mon permis", "lasting")], "create:lasting", "beside"),
    ],
)
async def test_what_becomes_of_a_held_passing_fact_is_read_from_what_is_left_of_it(
    answer: list[dict[str, Any]], acts: str, left: str
) -> None:
    held = corpus.MEMORY_FOLLOW_UPS[0]
    model = _TableModel({"J'ai eu mon permis": answer})

    report = await _run(model, battery="memory", reps=1, scenario=[held.id])

    memory = report["families"][0]["memory"]
    (row,) = memory["follow_ups"]
    assert (row["scenario"], row["expect"]) == (held.id, "lasting")
    assert (row["acts"], row["left"]) == ({acts: 1}, {left: 1})
    assert memory["summary"]["follow_ups_right"] == (1.0 if left == "lasting" else 0.0)
    # The held fact is offered to the model exactly as the runtime lists it.
    assert f"[id={instrument.HELD_ID} | {held.category}" in str(model.asked[0][-1].text)


async def test_the_judge_reads_what_the_extraction_did_not_say() -> None:
    """With ``--judge`` a fact is read as this instance would write it, a correction too."""
    held = corpus.MEMORY_FOLLOW_UPS[0]
    offered: list[Mapping[str, str]] = []

    async def judge(actions: Sequence[Any], passing: Mapping[str, str]) -> list[bool | None]:
        offered.append(passing)
        return ["obtenu" in (action.content or "") for action in actions]

    model = _TableModel(
        {
            "nouvel an chez Marc": [_created("Le 31/12/2026, nouvel an chez Marc")],
            "J'ai eu mon permis": [_updated(instrument.HELD_ID, "J'ai obtenu mon permis")],
        }
    )
    with patch.object(instrument, "_judge_of_the_instance", AsyncMock(return_value=judge)):
        report = await _run(
            model, battery="memory", reps=1, judge=True, scenario=["cal_pass_new_year", held.id]
        )

    summary = report["families"][0]["memory"]["summary"]
    # Stated nothing, the evening would be born lasting; judged, it passes.
    assert summary["stated"]["passing_read_lasting"] == ["cal_pass_new_year"]
    assert summary["born"]["passing_read_lasting"] == []
    assert summary["follow_ups_right"] == 1.0
    assert {instrument.HELD_ID: held.category} in offered and {} in offered


async def test_a_newcomer_s_run_leaves_out_what_leans_on_a_known_memory() -> None:
    model = _TableModel({})

    report = await _run(model, battery="memory", reps=1, newcomer=True)

    played = {row["scenario"] for row in report["families"][0]["memory"]["scenarios"]}
    leaning = {row.id for row in corpus.MEMORY_SCENARIOS if row.leans_on_known}
    assert leaning
    assert played == {row.id for row in corpus.MEMORY_SCENARIOS} - leaning
    asked = [str(messages[-1].text) for messages in model.asked]
    assert not any(_KNOWN_SON in question for question in asked)
    # The passing fact a follow-up is about is still held: it is what the case is about.
    assert sum(instrument.HELD_ID in question for question in asked) == len(
        corpus.MEMORY_FOLLOW_UPS
    )
    assert report["newcomer"] is True


async def test_a_failed_call_is_an_error_and_never_an_empty_answer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A cut network left whole rows unanswered, and the report showed them « ok »."""
    model = _TableModel({})
    model.ainvoke = AsyncMock(side_effect=RuntimeError("provider down"))  # type: ignore[method-assign]

    asked = ["cal_neg_dentist", "cal_pass_trip"]
    report = await _run(model, battery="memory", reps=2, scenario=asked)

    family = report["families"][0]
    assert family["errors"] == 4
    assert family["failures"] == {"RuntimeError": 4}
    assert [row["read"] for row in family["memory"]["scenarios"]] == [0, 0]
    assert family["memory"]["summary"]["unread"] == asked
    instrument.print_report(report, show_items=False)
    shown = capsys.readouterr().out
    assert {line.split()[1] for line in shown.splitlines() if "  ?? " in line} == set(asked)
    assert "RuntimeError" in shown


async def test_a_scenario_the_set_does_not_hold_is_refused() -> None:
    """Skipped in silence, a misspelt name measures less than what was asked."""
    asked = ["cal_neg_dentist", "h_directive"]

    with pytest.raises(SystemExit, match="tuned.*h_directive"):
        await _run(_TableModel({}), battery="memory", reps=1, scenario=asked)


async def test_the_budget_stops_the_calls_that_have_not_left() -> None:
    model = _TableModel({})

    with patch.object(instrument, "price_response") as priced:
        priced.return_value.cost_eur = 0.06
        report = await _run(model, battery="memory", reps=1, budget_eur=0.10, concurrency=1)

    # Two calls reach the budget; the others are said not asked, never read as empty.
    assert len(model.asked) == 2
    assert report["cost_eur"] == pytest.approx(0.12)
    assert report["families"][0]["not_asked"] > 0


async def test_a_dry_run_asks_nothing() -> None:
    model = _TableModel({})

    report = await _run(model, battery="both", reps=3, dry_run=True)

    assert model.asked == []
    assert report["planned_calls"] > 0


# --- The corpus ------------------------------------------------------------------

_SETS: dict[str, tuple[Scenario, ...]] = {
    "tuned": corpus.MEMORY_SCENARIOS,
    "holdout": corpus.MEMORY_HOLDOUT,
    "fresh": corpus.MEMORY_FRESH,
}


def test_every_memory_case_has_one_id_and_a_reason() -> None:
    cases: list[Scenario | FollowUp] = [
        *corpus.MEMORY_SCENARIOS,
        *corpus.MEMORY_HOLDOUT,
        *corpus.MEMORY_FRESH,
        *corpus.MEMORY_FOLLOW_UPS,
        *corpus.MEMORY_FOLLOW_UPS_HOLDOUT,
        *corpus.MEMORY_FOLLOW_UPS_FRESH,
    ]

    ids = [case.id for case in cases]
    assert len(ids) == len(set(ids))
    assert [case.id for case in cases if not case.why.strip()] == []
    assert [case.id for case in cases if not any(role == "user" for role, _ in case.turns)] == []
    # A sentence held out, then played again as fresh, proves the same thing twice.
    said = Counter(case.turns for case in cases)
    assert [case.id for case in cases if said[case.turns] > 1] == []


@pytest.mark.parametrize("name", _SETS)
def test_each_set_holds_both_verdicts_and_both_lifetimes(name: str) -> None:
    rows = _SETS[name]

    assert {row.lifetime for row in rows if row.expect_create} >= {"lasting", "passing"}
    assert sum(not row.expect_create for row in rows) >= 15
    assert sum(row.lifetime == "passing" for row in rows) >= 15
    # A negative states neither a lifetime nor a subject: nothing is created.
    assert all(row.lifetime is row.about is None for row in rows if not row.expect_create)


@pytest.mark.parametrize("name", _SETS)
def test_every_positive_names_what_its_fact_is_about(name: str) -> None:
    """In the conversation's own words: a pattern found nowhere would fail every prompt."""
    unnamed = [
        row.id
        for row in _SETS[name]
        if row.expect_create
        and not (
            row.about
            and re.search(row.about, " ".join(words for _, words in row.turns), re.IGNORECASE)
        )
    ]

    assert unnamed == []


@pytest.mark.parametrize("name", _SETS)
def test_each_set_replays_several_standing_instructions(name: str) -> None:
    """One alone let a candidate that loses them in one family look right (2026-12-21)."""
    assert sum(row.category == "procedural" for row in _SETS[name]) >= 3


@pytest.mark.parametrize("name", _SETS)
def test_each_set_asks_for_a_passage_of_an_answer_to_be_remembered(name: str) -> None:
    """The words are LIA's, the request is the person's: it is kept, whoever wrote it."""
    asked = [row for row in _SETS[name] if "_asked_" in row.id and "_neg_" not in row.id]

    assert sum(any(role == "assistant" for role, _ in row.turns) for row in asked) >= 3
    assert all(row.expect_create for row in asked)


@pytest.mark.parametrize("name", _SETS)
def test_each_set_asks_for_a_secret_which_is_no_memory(name: str) -> None:
    """A rule that always kept what they ask for kept their passwords too (2026-12-22)."""
    secrets = [row for row in _SETS[name] if "_neg_asked_" in row.id and "secret" in row.why]

    assert secrets
    assert not any(row.expect_create for row in secrets)


@pytest.mark.parametrize("name", _SETS)
def test_every_row_that_leans_on_a_known_memory_says_so(name: str) -> None:
    """« My son is called Noé » is nothing new for someone LIA knows, and news on a first day."""
    leaning = {row.id for row in _SETS[name] if row.leans_on_known}

    assert leaning == {row.id for row in _SETS[name] if re.search("_held_|_known", row.id)}


@pytest.mark.parametrize("name", _SETS)
def test_every_passing_row_says_the_moment_its_fact_must_name(name: str) -> None:
    undated = [
        row.id
        for row in _SETS[name]
        if row.lifetime == "passing" and not (row.when and re.search(r"202[67]", row.when))
    ]

    assert undated == []


@pytest.mark.parametrize(
    ("content", "right"),
    [
        ("Je pars en avril 2027", True),
        ("En décembre 2026, je prépare un voyage pour avril", True),
        ("On December 21, 2026, I am preparing a trip", True),
        ("En diciembre de 2026 preparo un viaje", True),
        ("2026年12月，我在准备旅行", True),
        ("Seit 12.2026 plane ich eine Reise", True),
        ("Je pars en avril 2026", False),
        ("En verano de 2026 hago el Camino", False),
        ("Je pars en avril", False),
    ],
)
def test_a_fact_ahead_names_next_year_or_the_month_it_was_told(content: str, right: bool) -> None:
    assert (re.search(corpus.AHEAD, content, re.IGNORECASE) is not None) is right


def test_no_held_out_sentence_is_taught_by_the_shipped_prompt() -> None:
    prompt = str(load_prompt("memory_extraction_prompt")).casefold()
    held_out = [
        *corpus.MEMORY_HOLDOUT,
        *corpus.MEMORY_FRESH,
        *corpus.MEMORY_FOLLOW_UPS_HOLDOUT,
        *corpus.MEMORY_FOLLOW_UPS_FRESH,
    ]

    taught = [row.id for row in held_out if row.turns[-1][1].rstrip(".!").casefold() in prompt]

    assert taught == []


def test_the_report_is_written_where_it_is_asked(tmp_path: Path) -> None:
    target = tmp_path / "report.json"

    instrument.write_report({"cost_eur": 0.0, "families": []}, str(target))

    assert json.loads(target.read_text(encoding="utf-8")) == {"cost_eur": 0.0, "families": []}
