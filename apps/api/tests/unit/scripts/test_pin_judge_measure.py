"""The memory-pin judgement bench (ADR-415): how a judgement is read against the
expected lifetime, held to the corpus's asymmetric acceptance — and that a run never
spends past its budget and keeps what it paid for.

The provider is injected: no test reaches a network or a database.
"""

from __future__ import annotations

import io
import json
from decimal import Decimal

import pytest

from scripts.memories import measure_pin_judge as bench
from scripts.memories.pin_judge_corpus import CASES, Case, Lifetime, Split
from src.infrastructure.llm.decision_types import DecisionAttempt, DecisionCharge
from src.infrastructure.llm.typesafe_client import NoulAnswer

pytestmark = pytest.mark.unit


def _case(case_id: str, lifetime: Lifetime, split: Split = "holdout") -> Case:
    return Case(case_id, split, "en", lifetime, "personal", f"fact {case_id}")


def _row(case_id: str, probability: float | None, *, draw: int = 0) -> bench.Judgement:
    lasting = None if probability is None else probability >= 0.35
    return bench.Judgement(
        case_id, draw, "success" if lasting is not None else "timeout", probability, lasting, 0, 1
    )


def _answered(probability: float, cost_eur: float = 0.01) -> DecisionAttempt:
    return DecisionAttempt(
        outcome="success",
        nouls={"selection": NoulAnswer(type="noul", noul=probability)},
        charge=DecisionCharge(
            model="m", input_tokens=1, output_tokens=1, cost_usd=cost_eur, cost_eur=cost_eur
        ),
        thresholds={"lasting": Decimal("0.35")},
    )


class TestTheCorpus:
    def test_ids_are_unique_and_both_lifetimes_stand_in_both_splits(self) -> None:
        assert len({case.case_id for case in CASES}) == len(CASES)
        for split in ("calibration", "holdout"):
            lifetimes = {case.lifetime for case in CASES if case.split == split}
            assert lifetimes == {"lasting", "passing"}, split

    def test_the_holdout_is_written_in_the_six_languages(self) -> None:
        languages = {case.lang for case in CASES if case.split == "holdout"}
        assert languages == {"en", "fr", "de", "es", "it", "zh"}


class TestReadingAJudgement:
    def test_each_error_is_filed_on_its_side(self) -> None:
        cases = [_case("L1", "lasting"), _case("L2", "lasting"), _case("P1", "passing")]
        rows = [_row("L1", 0.90), _row("L2", 0.20), _row("P1", 0.60)]

        report = bench.summarize(rows, cases)["holdout"]

        assert report.lasting_lost == [("L2", 0)]
        assert report.passing_kept == [("P1", 0)]
        assert (report.lasting_draws, report.passing_draws) == (2, 1)
        assert (report.lowest_lasting, report.highest_passing) == (0.20, 0.60)

    def test_an_undecided_draw_is_counted_apart_and_moves_no_separation(self) -> None:
        cases = [_case("L1", "lasting")]

        report = bench.summarize([_row("L1", None)], cases)["holdout"]

        assert (report.undecided, report.lasting_draws) == (1, 0)
        assert report.lowest_lasting is None and report.lasting_lost == []

    def test_a_case_judged_both_ways_is_unstable(self) -> None:
        cases = [_case("P1", "passing"), _case("P2", "passing")]
        rows = [_row("P1", 0.30), _row("P1", 0.40, draw=1), _row("P2", 0.10), _row("P2", 0.12)]

        assert bench.summarize(rows, cases)["holdout"].unstable == ["P1"]


class TestTheAcceptance:
    def test_one_lasting_fact_lost_on_the_holdout_fails(self) -> None:
        cases = [_case("L1", "lasting"), _case("P1", "passing")]
        reports = bench.summarize([_row("L1", 0.10), _row("P1", 0.10)], cases)

        assert bench.failed_criteria(reports) == [
            "holdout: 1 lasting facts judged passing (at most 0)"
        ]

    def test_passing_facts_kept_are_bounded_as_a_share(self) -> None:
        cases = [_case(f"P{i}", "passing") for i in range(4)]
        rows = [_row("P0", 0.9), _row("P1", 0.9), _row("P2", 0.1), _row("P3", 0.1)]

        assert bench.failed_criteria(bench.summarize(rows, cases)) == [
            "holdout: 2/4 passing facts judged lasting (at most 25%)"
        ]

    def test_the_calibration_split_is_never_an_acceptance(self) -> None:
        cases = [_case("L1", "lasting", "calibration")]

        assert bench.failed_criteria(bench.summarize([_row("L1", 0.0)], cases)) == []


class TestARun:
    async def test_it_stops_before_passing_its_budget_and_writes_each_row_as_it_lands(
        self,
    ) -> None:
        cases = [_case("L1", "lasting"), _case("L2", "lasting"), _case("L3", "lasting")]
        asked: list[str] = []
        out = io.StringIO()

        async def ask(case: Case) -> DecisionAttempt:
            asked.append(case.case_id)
            return _answered(0.9)

        rows = await bench.run(cases, draws=2, ask=ask, budget_eur=0.03, rows_out=out)

        # Three calls at €0.01 reach the budget: the fourth is never asked.
        assert asked == ["L1", "L1", "L2"]
        assert [row.lasting for row in rows] == [True, True, True]
        written = [json.loads(line) for line in out.getvalue().splitlines()]
        assert [(fact["case_id"], fact["draw"]) for fact in written] == [
            ("L1", 0),
            ("L1", 1),
            ("L2", 0),
        ]
        assert all("fact L" not in line for line in out.getvalue().splitlines())

    async def test_a_row_is_read_by_the_production_verdict_at_the_frozen_threshold(self) -> None:
        async def ask(case: Case) -> DecisionAttempt:
            return _answered(0.34)

        rows = await bench.run([_case("P1", "passing")], draws=1, ask=ask, budget_eur=1)

        assert (rows[0].probability, rows[0].lasting) == (0.34, False)
