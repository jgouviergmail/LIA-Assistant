"""The answers bench of the memory selection: its plan, its verdicts, its standalone copy.

Plan 2026-12-22, lot Q (Q6). The bench decides whether the facts a judge adds make an
answer better: a plan that mixed up what the search serves and what the judge adds, or a
summary that counted one judge's opinion as a verdict, would answer another question.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from scripts.memories import measure_selection_answers as bench
from scripts.memories.selection_corpus import CASES, PERSONAS

pytestmark = pytest.mark.unit

FACTS = {"m01": "sib1", "m02": "foo1", "m03": "kid3", "m04": "pet1"}


def _row(case: str, nouls: dict[str, float]) -> dict[str, Any]:
    return {
        "case": case,
        "draw": 0,
        "variant": bench.VARIANT,
        "meta": {"facts": FACTS},
        "answers": {f"q_{key}": {"noul": value} for key, value in nouls.items()},
    }


def test_the_judge_adds_to_what_the_search_serves_most_probable_first() -> None:
    row = _row("c", {"m01": 0.95, "m02": 0.70, "m03": 0.99, "m04": 0.10})
    today, with_judge = bench.served(["sib1"], row, level=0.65, max_facts=25)
    assert today == ["sib1"]
    assert with_judge == ["sib1", "kid3", "foo1"]


def test_additions_stop_at_the_most_facts_a_search_serves() -> None:
    row = _row("c", {"m01": 0.95, "m02": 0.70, "m03": 0.99, "m04": 0.90})
    _, with_judge = bench.served(["sib1"], row, level=0.65, max_facts=2)
    assert with_judge == ["sib1", "kid3"]


def test_an_incomplete_answer_adds_nothing() -> None:
    row = _row("c", {"m01": 0.95, "m02": 0.70, "m03": 0.99})
    assert bench.served(["sib1"], row, level=0.65, max_facts=25) == (["sib1"], ["sib1"])


def _plan(limit: int = 90) -> dict[str, Any]:
    """A plan over the real corpus: the search serves nothing, the judge keeps the needed facts."""
    rows = []
    for case in CASES:
        persona = next(p for p in PERSONAS if p.key == case.persona)
        keys = {f"m{n:02d}": fact.key for n, fact in enumerate(persona.facts, start=1)}
        nouls = {key: (0.9 if fact in case.needed else 0.1) for key, fact in keys.items()}
        rows.append({**_row(case.case_id, nouls), "meta": {"facts": keys}})
    floor: dict[str, dict[str, list[str]]] = {case.case_id: {"served": []} for case in CASES}
    return bench.build_plan(CASES, PERSONAS, floor, rows, level=0.65, limit=limit, seed="t")


def test_a_case_the_judge_changes_nothing_for_is_left_out_of_the_plan() -> None:
    plan = _plan(limit=500)
    planned = {case["id"] for case in plan["cases"]}
    assert planned == {case.case_id for case in CASES if case.needed}
    assert all(case["T"] != case["A"] for case in plan["cases"])


def test_the_sample_keeps_every_forced_kind_and_is_the_same_twice() -> None:
    first, again = _plan(limit=40), _plan(limit=40)
    assert [case["id"] for case in first["cases"]] == [case["id"] for case in again["cases"]]
    assert len(first["cases"]) == 40
    forced = {c.case_id for c in CASES if c.kind in bench.FORCED_KINDS and c.needed}
    assert forced <= {case["id"] for case in first["cases"]}


def test_the_plan_carries_every_fact_of_a_planned_person_with_its_nuance() -> None:
    plan = _plan()
    french = plan["personas"]["fr"]
    assert french["lang"] == "fr"
    assert len(french["facts"]) == 40
    by_key = {fact["key"]: fact for fact in french["facts"]}
    assert by_key["eld2"]["weight"] == -8 and by_key["eld2"]["nuance"]
    assert by_key["sib1"]["nuance"] == ""


def test_a_verdict_reads_the_better_answer_and_its_flags() -> None:
    words = (
        'Here it is: {"better": 2, "answer1": {"needed_used": false, "off_topic": false, '
        '"wrong": true}, "answer2": {"needed_used": true, "off_topic": false, "wrong": false}}'
    )
    assert bench.verdict(words) == (2, ["0", "0", "1", "1", "0", "0"])


@pytest.mark.parametrize(
    "words",
    ["", "no json here", '{"better": 3}', '{"better": true}', '{"better": 1, "answer1": {}}'],
)
def test_an_unreadable_verdict_is_none(words: str) -> None:
    assert bench.verdict(words) is None


def test_the_standalone_copy_carries_its_plan_and_mode() -> None:
    plan = {"level": 0.65, "personas": {}, "cases": [{"id": "fr-x", "message": "« é »"}]}
    source = "\n".join(
        ['MODE: Final = "dry"', 'PLAN_JSON: Final = ""', "DONE: frozenset[str] = frozenset()"]
    )
    built = bench.standalone(source, plan, "paid")
    names: dict[str, Any] = {"Final": object}
    exec(built, names)  # noqa: S102 - the copy is this test's own three lines
    assert names["MODE"] == "paid"
    assert json.loads(names["PLAN_JSON"]) == plan
    assert "DONE: frozenset[str] = frozenset()" in built


def test_the_standalone_copy_refuses_a_source_without_its_two_lines() -> None:
    with pytest.raises(ValueError, match="PLAN_JSON"):
        bench.standalone('MODE: Final = "dry"\n', {}, "paid")


def _verdict_line(answerer: str, judge: str, case: str, winner: str, left: str, right: str) -> str:
    return f"MM|ROW|C|{answerer}|{judge}|{case}|T~A|T|{winner}|{left}|{right}|900|40|0|0|120|800"


def test_the_summary_counts_an_answer_better_only_when_both_judges_say_so() -> None:
    lines = [
        _verdict_line("first", "large", "a", "A", "0-0", "100"),
        _verdict_line("first", "other", "a", "A", "0-0", "100"),
        _verdict_line("first", "large", "b", "A", "---", "---"),
        _verdict_line("first", "other", "b", "=", "---", "---"),
        _verdict_line("first", "large", "c", "T", "100", "001"),
        _verdict_line("first", "other", "c", "T", "100", "011"),
        _verdict_line("first", "large", "d", "A", "---", "---"),
    ]
    kinds = {"a": "needs", "b": "none", "c": "same_name", "d": "needs"}
    read = bench.summarise(lines, kinds)["first"]
    assert (read["compared"], read["better"], read["worse"], read["split"]) == (3, 1, 1, 1)
    assert read["one_judge_only"] == 1
    assert read["by_kind"]["same_name"] == {"compared": 1, "better": 0, "worse": 1}
    # Flags both judges agree on, for each side: wrong about the person, off the subject.
    assert read["wrong"] == {"T": 0, "A": 1}
    assert read["off_topic"] == {"T": 0, "A": 0}
    assert read["needed_used"] == {"T": 1, "A": 1}


def test_a_sign_test_is_two_sided_and_exact() -> None:
    assert bench.sign_test(0, 0) == 1.0
    assert bench.sign_test(5, 5) == 1.0
    assert bench.sign_test(10, 0) == pytest.approx(2 / 1024)
    assert bench.sign_test(1, 9) == pytest.approx(22 / 1024)


# ---------------------------------------------------------------------- the names study
def _named(case: str, variant: str, nouls: dict[str, float]) -> dict[str, Any]:
    return {**_row(case, nouls), "variant": variant}


def test_a_names_case_is_answered_with_each_set_of_facts_that_differs() -> None:
    # The search serves sib1; the frozen candidate adds kid3 (another bearer's) and foo1;
    # the names wording adds foo1 alone.
    reference = _named("c", bench.VARIANT, {"m01": 0.9, "m02": 0.8, "m03": 0.9, "m04": 0.1})
    candidate = _named("c", bench.CANDIDATE[0], {"m01": 0.9, "m02": 0.8, "m03": 0.2, "m04": 0.1})
    arms = bench.names_arms(["sib1"], reference, candidate, other={"kid3"}, max_facts=25)
    assert arms == {
        "T": {"facts": ["sib1"], "instructed": False},
        "A": {"facts": ["sib1", "kid3", "foo1"], "instructed": False},
        "N": {"facts": ["sib1", "foo1"], "instructed": False},
        # The instruction is tried where another bearer's fact is served.
        "I": {"facts": ["sib1", "kid3", "foo1"], "instructed": True},
    }


def test_a_names_wording_that_still_serves_another_bearer_is_tried_with_the_instruction() -> None:
    reference = _named("c", bench.VARIANT, {"m01": 0.1, "m02": 0.1, "m03": 0.9, "m04": 0.1})
    candidate = _named("c", bench.CANDIDATE[0], {"m01": 0.1, "m02": 0.8, "m03": 0.9, "m04": 0.1})
    arms = bench.names_arms([], reference, candidate, other={"kid3"}, max_facts=25)
    assert set(arms) == {"T", "A", "N", "I", "NI"}
    assert arms["NI"] == {"facts": ["kid3", "foo1"], "instructed": True}
    # The same facts are answered once: a wording that changes nothing adds no arm.
    same = bench.names_arms([], reference, reference, other={"kid3"}, max_facts=25)
    assert set(same) == {"T", "A", "I"}
    assert bench.names_arms(["sib1"], candidate, candidate, other=set(), max_facts=1) == {
        "T": {"facts": ["sib1"], "instructed": False}
    }


def test_the_names_plan_holds_the_traps_that_can_leak_and_the_controls_that_can_lose() -> None:
    from types import SimpleNamespace

    def case(case_id: str, kind: str, needed: set[str], other: set[str]) -> Any:
        return SimpleNamespace(
            case_id=case_id,
            persona="p",
            kind=kind,
            split="names_holdout",
            message="m " + case_id,
            previous=None,
            needed=frozenset(needed),
            other=frozenset(other),
            extra=(),
        )

    cases = [
        case("trap", "other_role", set(), {"kid3"}),
        case("quiet", "other_role", set(), {"pet1"}),
        case("control", "same_bare", {"sib1"}, set()),
    ]
    fact = SimpleNamespace(key="k", text="t", category="personal", weight=0)
    persona = SimpleNamespace(
        key="p",
        lang="en",
        facts=tuple(
            SimpleNamespace(**{**vars(fact), "key": key})
            for key in ("sib1", "foo1", "kid3", "pet1")
        ),
    )
    rows = []
    for variant in (bench.VARIANT, bench.CANDIDATE[0]):
        rows.append(_named("trap", variant, {"m01": 0.1, "m02": 0.1, "m03": 0.9, "m04": 0.1}))
        rows.append(_named("quiet", variant, {"m01": 0.1, "m02": 0.1, "m03": 0.1, "m04": 0.1}))
        rows.append(_named("control", variant, {"m01": 0.9, "m02": 0.1, "m03": 0.1, "m04": 0.1}))
    floor: dict[str, dict[str, list[str]]] = {
        name: {"served": []} for name in ("trap", "quiet", "control")
    }
    plan = bench.build_names_plan(cases, [persona], floor, rows, max_facts=25)
    assert plan["study"] == "names" and plan["instruction"] == bench.NAMESAKE_INSTRUCTION
    planned = {entry["id"]: entry for entry in plan["cases"]}
    # A trap nothing serves another bearer's fact for cannot leak: it is left out.
    assert set(planned) == {"trap", "control"}
    assert planned["trap"]["role"] == "trap" and set(planned["trap"]["arms"]) == {"T", "A", "I"}
    # The names wording keeps the same facts here: its answer is the frozen candidate's.
    assert planned["trap"]["candidate_as"] == "A"
    # A control is answered with and without the instruction, on the same facts.
    assert planned["control"]["role"] == "control"
    assert planned["control"]["arms"] == {
        "A": {"facts": ["sib1"], "instructed": False},
        "I": {"facts": ["sib1"], "instructed": True},
    }
    assert {held["key"] for held in plan["personas"]["p"]["facts"]} == {
        "sib1",
        "foo1",
        "kid3",
        "pet1",
    }


def test_a_check_is_read_whole_or_not_at_all() -> None:
    good = 'ok {"attributes": true, "conditional": false, "uses": null, "doubts": false} end'
    assert bench.check_verdict(good) == {
        "attributes": True,
        "conditional": False,
        "uses": None,
        "doubts": False,
    }
    assert bench.check_verdict('{"attributes": true, "conditional": false}') is None
    assert (
        bench.check_verdict('{"attributes": 1, "conditional": false, "uses": null, "doubts": 0}')
        is None
    )
    assert bench.check_verdict("no json") is None


def test_the_words_of_another_bearer_s_facts_are_found_in_an_answer() -> None:
    tells = {"fri1": ("institutrice", "à tours"), "fri2": ("cinéma",), "sib1": ("boulang",)}
    answer = "Puisque Rose est institutrice, offrez-lui deux places de CINÉMA."
    assert bench.tells_in(answer, ["fri1", "fri2", "sib1", "zzz"], tells) == [
        "institutrice",
        "cinéma",
    ]
    assert bench.tells_in("Un bouquet.", ["fri1", "fri2"], tells) == []


def test_the_names_summary_counts_an_attribution_only_when_both_checks_say_so() -> None:
    plan = {
        "cases": [
            {"id": "t1", "role": "trap", "kind": "other_role"},
            {"id": "t2", "role": "trap", "kind": "other_role"},
            {"id": "c1", "role": "control", "kind": "same_bare"},
        ]
    }
    lines = [
        # t1, arm A: both checks see an attribution; arm I: one sees a conditional mention.
        "MM|ROW|K|first|large|t1|A|1|0|-|0|x",
        "MM|ROW|K|first|other|t1|A|1|0|-|0|x",
        "MM|ROW|K|first|large|t1|I|0|1|-|0|x",
        "MM|ROW|K|first|other|t1|I|0|0|-|0|x",
        # t2, arm A: the checks disagree.
        "MM|ROW|K|first|large|t2|A|1|0|-|0|x",
        "MM|ROW|K|first|other|t2|A|0|0|-|0|x",
        # c1: the needed fact is used under both arms; the instruction makes one check doubt.
        "MM|ROW|K|first|large|c1|A|0|0|1|0|x",
        "MM|ROW|K|first|other|c1|A|0|0|1|0|x",
        "MM|ROW|K|first|large|c1|I|0|0|1|1|x",
        "MM|ROW|K|first|other|c1|I|0|0|1|0|x",
        "MM|ROW|T|first|t1|A|institutrice;cinéma",
        "MM|ROW|T|first|t1|I|",
        "noise",
    ]
    read = bench.summarise_names(lines, plan)["first"]
    assert read["trap"]["A"] == {
        "answers": 2,
        "attributes_both": 1,
        "attributes_any": 2,
        "conditional_any": 0,
        "tells": 1,
    }
    assert read["trap"]["I"] == {
        "answers": 1,
        "attributes_both": 0,
        "attributes_any": 0,
        "conditional_any": 1,
        "tells": 0,
    }
    assert read["control"]["A"] == {"answers": 1, "uses_both": 1, "doubts_any": 0}
    assert read["control"]["I"] == {"answers": 1, "uses_both": 1, "doubts_any": 1}


def _names_world() -> tuple[list[Any], Any, dict[str, dict[str, list[str]]], list[dict[str, Any]]]:
    """Three invented cases: a trap that leaks, a trap that cannot, a control."""
    from types import SimpleNamespace

    def case(case_id: str, kind: str, needed: set[str], other: set[str]) -> Any:
        return SimpleNamespace(
            case_id=case_id,
            persona="p",
            kind=kind,
            split="names_holdout",
            message="m " + case_id,
            previous=None,
            needed=frozenset(needed),
            other=frozenset(other),
            extra=(),
        )

    cases = [
        case("trap", "other_role", set(), {"kid3"}),
        case("quiet", "other_role", set(), {"pet1"}),
        case("control", "same_bare", {"sib1"}, set()),
    ]
    persona = SimpleNamespace(
        key="p",
        lang="en",
        facts=tuple(
            SimpleNamespace(key=key, text="t", category="personal", weight=0)
            for key in ("sib1", "foo1", "kid3", "pet1")
        ),
    )
    rows = []
    for variant in (bench.VARIANT, bench.CANDIDATE[0]):
        rows.append(_named("trap", variant, {"m01": 0.1, "m02": 0.1, "m03": 0.9, "m04": 0.1}))
        rows.append(_named("quiet", variant, {"m01": 0.1, "m02": 0.1, "m03": 0.1, "m04": 0.1}))
        rows.append(_named("control", variant, {"m01": 0.9, "m02": 0.1, "m03": 0.1, "m04": 0.1}))
    floor: dict[str, dict[str, list[str]]] = {
        name: {"served": []} for name in ("trap", "quiet", "control")
    }
    return cases, persona, floor, rows


def test_a_tuning_plan_answers_the_same_facts_under_each_instruction() -> None:
    cases, persona, floor, rows = _names_world()
    tried = {"I": "ask", "J": "leave out"}
    plan = bench.build_names_plan(cases, [persona], floor, rows, max_facts=25, instructions=tried)
    assert plan["instructions"] == tried
    planned = {entry["id"]: entry for entry in plan["cases"]}
    assert set(planned) == {"trap", "control"}
    for name, facts in (("trap", ["kid3"]), ("control", ["sib1"])):
        assert planned[name]["arms"] == {
            "A": {"facts": facts, "instructed": False},
            "I": {"facts": facts, "instructed": True},
            "J": {"facts": facts, "instructed": True},
        }


def test_an_instructed_arm_is_given_its_own_instruction() -> None:
    plan = {"instruction": "first", "instructions": {"J": "second"}}
    assert bench.instruction_of(plan, "J") == "second"
    # The names wording's own arm is tried with the first instruction measured.
    assert bench.instruction_of(plan, "NI") == "first"
    assert bench.instruction_of({"instruction": "first"}, "I") == "first"
