"""The contract « Terminé quand… » of a ticket, as rules (lot 29b).

Everything here is pure: what the owner's words say the criteria are, what a
check's findings decide, which column each decision lands in, and how a verdict
survives its JSON column. The model never decides any of this — it only reports,
criterion by criterion, what it found.
"""

from __future__ import annotations

import pytest

from src.core.constants import (
    WORKBOARD_CONTRACT_NOTE_MAX_CHARS,
    WORKBOARD_CONTRACT_QUESTION_MAX_CHARS,
)
from src.domains.workboard.constants import TicketStatus
from src.domains.workboard.contract import (
    ContractOutcome,
    ContractVerdict,
    CriterionStatus,
    CriterionVerdict,
    Finding,
    UnverifiedReason,
    column_for,
    criteria_of,
    decide,
    passes_used,
    unverified,
)

pytestmark = pytest.mark.unit

TWO = ("The venue is booked for 14 March", "Paul has the guest list")


def _decide(
    findings: list[Finding],
    *,
    question: str = "",
    criteria: tuple[str, ...] = TWO,
    passes: int = 0,
    max_passes: int = 2,
    runs_left: int = 5,
) -> ContractVerdict:
    return decide(
        findings,
        question=question,
        criteria=criteria,
        passes=passes,
        max_passes=max_passes,
        runs_left=runs_left,
        run_id="run-1",
    )


class TestTheCriteriaAreTheOwnersLines:
    def test_one_line_is_one_criterion(self) -> None:
        assert criteria_of("The venue is booked") == ("The venue is booked",)

    def test_list_markers_are_not_part_of_a_criterion(self) -> None:
        text = "- a\n* b\n• c\n– d\n1. e\n2) f\n10. g"
        assert criteria_of(text) == ("a", "b", "c", "d", "e", "f", "g")

    def test_a_number_that_is_not_a_marker_stays(self) -> None:
        assert criteria_of("1.5 kg of flour bought\n2025 budget approved") == (
            "1.5 kg of flour bought",
            "2025 budget approved",
        )

    def test_blank_lines_and_bare_markers_say_nothing(self) -> None:
        assert criteria_of("\n  \n- \n*\nreal one\n") == ("real one",)

    @pytest.mark.parametrize("text", [None, "", "   ", "\n\n"])
    def test_no_words_no_contract(self, text: str | None) -> None:
        assert criteria_of(text) == ()


class TestWhatTheFindingsDecide:
    def test_every_criterion_met_is_a_kept_contract(self) -> None:
        verdict = _decide([Finding(1, "met", "Booked"), Finding(2, "met", "Sent on Monday")])
        assert verdict.outcome is ContractOutcome.MET
        assert [c.status for c in verdict.criteria] == [CriterionStatus.MET] * 2
        # The cycle is over: the next one starts with every pass available.
        assert verdict.passes == 0

    def test_a_gap_still_within_reach_buys_one_more_pass(self) -> None:
        verdict = _decide([Finding(1, "met", "Booked"), Finding(2, "missing", "Not sent")])
        assert verdict.outcome is ContractOutcome.RETRY
        assert verdict.passes == 1

    def test_the_passes_are_bounded(self) -> None:
        findings = [Finding(1, "met", ""), Finding(2, "missing", "Not sent")]
        assert _decide(findings, passes=1).outcome is ContractOutcome.RETRY
        verdict = _decide(findings, passes=2)
        assert verdict.outcome is ContractOutcome.UNMET
        assert verdict.passes == 0

    def test_no_run_left_is_no_pass_left(self) -> None:
        verdict = _decide([Finding(1, "missing", ""), Finding(2, "met", "")], runs_left=0)
        assert verdict.outcome is ContractOutcome.UNMET

    def test_no_pass_allowed_never_retries(self) -> None:
        verdict = _decide([Finding(1, "missing", ""), Finding(2, "met", "")], max_passes=0)
        assert verdict.outcome is ContractOutcome.UNMET

    def test_a_blocker_asks_the_person_whatever_else_is_missing(self) -> None:
        verdict = _decide(
            [Finding(1, "blocked", "Two dates fit"), Finding(2, "missing", "")],
            question="Which date do you prefer, 14 or 21 March?",
        )
        assert verdict.outcome is ContractOutcome.BLOCKED
        assert verdict.question == "Which date do you prefer, 14 or 21 March?"
        assert verdict.passes == 0

    def test_a_blocker_with_no_question_is_no_judgement(self) -> None:
        verdict = _decide([Finding(1, "blocked", ""), Finding(2, "met", "")], question="  ")
        assert verdict.outcome is ContractOutcome.UNVERIFIED
        assert verdict.reason is UnverifiedReason.MALFORMED

    @pytest.mark.parametrize(
        "findings",
        [
            [Finding(1, "met", "")],  # a criterion nobody judged
            [Finding(1, "met", ""), Finding(1, "met", "")],  # one judged twice
            [Finding(1, "met", ""), Finding(3, "met", "")],  # a criterion that does not exist
            [Finding(0, "met", ""), Finding(2, "met", "")],
            [Finding(1, "met", ""), Finding(2, "probably", "")],  # a status nobody declared
        ],
    )
    def test_a_partial_judgement_is_never_read_as_one(self, findings: list[Finding]) -> None:
        verdict = _decide(findings)
        assert verdict.outcome is ContractOutcome.UNVERIFIED
        assert verdict.reason is UnverifiedReason.MALFORMED
        assert verdict.criteria == ()

    def test_findings_in_any_order_land_on_their_criterion(self) -> None:
        verdict = _decide([Finding(2, "met", "Sent"), Finding(1, "missing", "Not booked")])
        assert [(c.text, c.status) for c in verdict.criteria] == [
            (TWO[0], CriterionStatus.MISSING),
            (TWO[1], CriterionStatus.MET),
        ]

    def test_the_criteria_are_the_owners_words_never_the_judges(self) -> None:
        verdict = _decide([Finding(1, "met", ""), Finding(2, "met", "")])
        assert tuple(c.text for c in verdict.criteria) == TWO

    def test_what_the_judge_wrote_is_cut_never_refused(self) -> None:
        verdict = _decide(
            [Finding(1, "blocked", "x" * 5000), Finding(2, "met", " spaced ")],
            question="q" * 5000,
        )
        assert len(verdict.criteria[0].evidence) <= WORKBOARD_CONTRACT_NOTE_MAX_CHARS
        assert verdict.criteria[1].evidence == "spaced"
        assert len(verdict.question) <= WORKBOARD_CONTRACT_QUESTION_MAX_CHARS

    def test_a_check_that_could_not_judge_says_why(self) -> None:
        verdict = unverified(UnverifiedReason.JUDGE_FAILED, run_id="run-1")
        assert verdict.outcome is ContractOutcome.UNVERIFIED
        assert verdict.reason is UnverifiedReason.JUDGE_FAILED
        assert verdict.passes == 0


class TestWhereEachDecisionLands:
    @pytest.mark.parametrize(
        ("outcome", "close_when_met", "column"),
        [
            (ContractOutcome.MET, False, TicketStatus.VALIDATING),
            (ContractOutcome.MET, True, TicketStatus.DONE),
            (ContractOutcome.RETRY, True, TicketStatus.TODO),
            (ContractOutcome.UNMET, True, TicketStatus.VALIDATING),
            (ContractOutcome.BLOCKED, True, TicketStatus.WAITING),
            (ContractOutcome.UNVERIFIED, True, TicketStatus.VALIDATING),
        ],
    )
    def test_the_column(
        self, outcome: ContractOutcome, close_when_met: bool, column: TicketStatus
    ) -> None:
        verdict = ContractVerdict(outcome=outcome, run_id="run-1")
        assert column_for(verdict, close_when_met=close_when_met) == column.value

    def test_every_outcome_has_a_column(self) -> None:
        for outcome in ContractOutcome:
            column_for(ContractVerdict(outcome=outcome), close_when_met=False)


class TestAVerdictSurvivesItsColumn:
    @pytest.mark.parametrize(
        "verdict",
        [
            ContractVerdict(
                outcome=ContractOutcome.RETRY,
                criteria=(
                    CriterionVerdict(TWO[0], CriterionStatus.MET, "Booked"),
                    CriterionVerdict(TWO[1], CriterionStatus.MISSING, "Not sent"),
                ),
                passes=1,
                run_id="run-1",
            ),
            ContractVerdict(
                outcome=ContractOutcome.BLOCKED,
                criteria=(CriterionVerdict(TWO[0], CriterionStatus.BLOCKED, "Two dates"),),
                question="Which date?",
                run_id="run-2",
            ),
            unverified(UnverifiedReason.QUOTA, run_id="run-3"),
        ],
    )
    def test_round_trip(self, verdict: ContractVerdict) -> None:
        payload = verdict.to_payload()
        assert ContractVerdict.from_payload(payload) == verdict

    def test_every_field_travels(self) -> None:
        """A field added to the verdict and forgotten by the payload is lost on the
        next read — the round trip names them all."""
        payload = ContractVerdict(outcome=ContractOutcome.MET).to_payload()
        assert set(payload) == {"outcome", "criteria", "question", "reason", "passes", "run_id"}

    @pytest.mark.parametrize(
        "payload",
        [None, {}, {"outcome": "nonsense"}, {"outcome": "met", "criteria": [{"status": "x"}]}],
    )
    def test_an_unreadable_payload_reads_as_no_verdict(self, payload: object) -> None:
        assert ContractVerdict.from_payload(payload) is None


class TestThePassesOfACycle:
    def test_a_pending_pass_on_the_same_criteria_counts(self) -> None:
        verdict = ContractVerdict(
            outcome=ContractOutcome.RETRY,
            criteria=tuple(CriterionVerdict(text, CriterionStatus.MISSING, "") for text in TWO),
            passes=1,
        )
        assert passes_used(verdict.to_payload(), TWO) == 1

    def test_a_verdict_on_other_criteria_is_stale(self) -> None:
        verdict = ContractVerdict(
            outcome=ContractOutcome.RETRY,
            criteria=(CriterionVerdict("Old wording", CriterionStatus.MISSING, ""),),
            passes=2,
        )
        assert passes_used(verdict.to_payload(), TWO) == 0

    @pytest.mark.parametrize(
        "outcome", [o for o in ContractOutcome if o is not ContractOutcome.RETRY]
    )
    def test_an_ended_cycle_leaves_every_pass(self, outcome: ContractOutcome) -> None:
        verdict = ContractVerdict(
            outcome=outcome,
            criteria=tuple(CriterionVerdict(text, CriterionStatus.MET, "") for text in TWO),
            passes=2,
        )
        assert passes_used(verdict.to_payload(), TWO) == 0

    def test_no_verdict_no_pass_used(self) -> None:
        assert passes_used(None, TWO) == 0
