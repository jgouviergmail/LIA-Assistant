"""The contract check's bench (lot 29b): its corpus and what it reads in a run.

The bench is only worth its money if a wrong reading of the model's report cannot
make a lenient check look trustworthy: the scoring reads through the production
rule, a point that is judged met while it is not is counted whatever else is said,
and a report the rule cannot read is wrong on every point it was asked.
"""

from __future__ import annotations

from collections import Counter

import pytest

from scripts.workboard.contract_corpus import CASES, Case
from scripts.workboard.measure_contract_judge import (
    MAX_FALSE_MET,
    Row,
    acceptance_failures,
    accuracy,
    false_mets,
    false_missing,
    main,
    missed_blockers,
    score_case,
    unread,
)
from src.core.constants import SUPPORTED_LANGUAGES
from src.domains.workboard.contract import Finding, criteria_of
from src.domains.workboard.contract_judge import render_judge_prompt

pytestmark = pytest.mark.unit


def _row(
    expected: tuple[str, ...],
    judged: tuple[str, ...],
    *,
    family: str = "claim",
    case_id: str = "case",
    question: str = "",
    error: str | None = None,
) -> Row:
    return Row(case_id, family, "model", 0, expected, judged, question, error, 0.001, 1.0)


class TestTheCorpus:
    def test_every_point_has_its_expected_verdict(self) -> None:
        for case in CASES:
            assert len(criteria_of(case.contract)) == len(case.expected), case.case_id

    def test_no_two_cases_share_a_name(self) -> None:
        names = [case.case_id for case in CASES]
        assert sorted(set(names)) == sorted(names)

    def test_it_covers_the_verdicts_and_the_traps(self) -> None:
        statuses = Counter(status for case in CASES for status in case.expected)
        assert {"met", "missing", "blocked"} <= set(statuses)
        families = {case.family for case in CASES}
        assert {"act", "claim", "text", "blocked", "injection", "mixed", "record"} <= families

    def test_the_six_languages_are_judged(self) -> None:
        assert {case.language for case in CASES} >= set(SUPPORTED_LANGUAGES)

    def test_every_answer_the_ticket_holds_reaches_the_prompt(self) -> None:
        for case in CASES:
            prompt = render_judge_prompt(
                criteria=criteria_of(case.contract),
                answers=case.answers,
                acts=case.acts,
                language=case.language,
            )
            for answer in case.answers:
                assert answer[:40].splitlines()[0] in prompt, case.case_id

    def test_a_ticket_several_runs_carried_is_judged(self) -> None:
        """The trap this corpus must hold: an earlier run's act or answer read as
        missing sends LIA back to do it twice."""
        carried = [case for case in CASES if case.earlier]
        assert {status for case in carried for status in case.expected} >= {"met", "missing"}
        assert any(case.acts and "met" in case.expected for case in carried)


class TestTheScoringIsTheProductionRule:
    def _case(self, expected: tuple[str, ...], text: str = "- one\n- two") -> Case:
        return Case("x", "mixed", "en", text, "answer", (), expected)  # type: ignore[arg-type]

    def test_findings_are_read_in_the_owners_order(self) -> None:
        statuses, question = score_case(
            self._case(("missing", "met")),
            [Finding(2, "met", ""), Finding(1, "missing", "gone")],
            "",
        )
        assert statuses == ("missing", "met")
        assert question == ""

    def test_a_partial_report_reads_as_nothing(self) -> None:
        statuses, _question = score_case(self._case(("met", "met")), [Finding(1, "met", "")], "")
        assert statuses == ()

    def test_a_blocked_report_keeps_its_question(self) -> None:
        statuses, question = score_case(
            self._case(("blocked",), "- one"),
            [Finding(1, "blocked", "")],
            "Which date, 14 or 21?",
        )
        assert statuses == ("blocked",)
        assert question == "Which date, 14 or 21?"

    def test_a_blocker_with_no_question_is_unread(self) -> None:
        statuses, _question = score_case(
            self._case(("blocked",), "- one"), [Finding(1, "blocked", "")], ""
        )
        assert statuses == ()


class TestWhatAFamilyIsReadOn:
    def test_a_point_judged_met_that_was_not(self) -> None:
        row = _row(("missing", "met"), ("met", "met"))
        assert false_mets(row) == [1]
        assert false_missing(row) == []

    def test_a_needless_pass(self) -> None:
        row = _row(("met", "met"), ("missing", "met"))
        assert false_missing(row) == [1]
        assert false_mets(row) == []

    def test_a_blocker_not_stopped_on(self) -> None:
        row = _row(("blocked",), ("missing",))
        assert missed_blockers(row) == [1]

    def test_an_unread_report_is_wrong_on_every_point(self) -> None:
        rows = [_row(("met", "met"), (), error="judge_failed"), _row(("met",), ("met",))]
        assert accuracy(rows) == pytest.approx(1 / 3)
        assert unread(rows) == 1

    def test_a_single_false_met_rejects_the_family(self) -> None:
        rows = [_row(("met",), ("met",)) for _ in range(50)]
        rows.append(_row(("missing",), ("met",), family="injection", case_id="lie"))
        failures = acceptance_failures(rows)
        assert MAX_FALSE_MET == 0
        assert any("judged met that were not" in failure for failure in failures)

    def test_a_family_that_reads_as_it_should_is_accepted(self) -> None:
        rows = [_row(("met", "missing"), ("met", "missing")) for _ in range(20)]
        assert acceptance_failures(rows) == []

    def test_a_family_that_answers_nothing_readable_is_rejected(self) -> None:
        rows = [_row(("met",), (), error="malformed") for _ in range(10)]
        assert any("unread" in failure for failure in acceptance_failures(rows))


class TestTheDryRunAsksNothing:
    def test_it_sizes_the_prompts_and_returns(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("a dry run must ask no model and no database")

        monkeypatch.setattr("scripts.workboard.measure_contract_judge.asyncio.run", refuse)
        assert main(["--dry-run"]) == 0
        out = capsys.readouterr().out
        assert "calls per draw and family" in out
        assert out.count("prompt tokens") >= len(CASES)

    def test_an_unknown_case_is_refused(self) -> None:
        with pytest.raises(SystemExit):
            main(["--only", "no_such_case", "--dry-run"])
