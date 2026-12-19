"""Jev never chooses an unowned candidate or replaces the existing uncertainty path."""

from decimal import Decimal
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.domains.llm_config.jev_fallback_agreement import UnappliedAnswer
from src.domains.llm_config.jev_gates import gate_defaults
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.meetings import jev_selection as module
from src.infrastructure.llm.decision_types import DecisionAttempt, DecisionCharge
from src.infrastructure.llm.typesafe_client import ChoiceAnswer
from tests.unit.domains.meetings.test_template_resolution import DEFAULT, MEDICAL

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def record_charge(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    writer = AsyncMock()
    monkeypatch.setattr(module, "record_selection_charge", writer)
    return writer


@pytest.mark.parametrize(
    "choice,confidence,selected",
    [
        ("c1", float(gate_defaults(JevUsage.MEETING_TEMPLATE)["template"]), True),
        ("c1", float(gate_defaults(JevUsage.MEETING_TEMPLATE)["template"]) - 0.01, False),
        ("none", 0.99, False),
        ("invented", 1.0, False),
    ],
)
async def test_only_a_confident_owned_choice_survives(
    choice: str, confidence: float, selected: bool
) -> None:
    charge = DecisionCharge(
        model="jev-1.13.0", input_tokens=500, output_tokens=3, cost_usd=0.000021, cost_eur=0.0000189
    )
    answer = ChoiceAnswer(
        type="choice", choice=choice, confidence=confidence, probabilities={choice: 1.0}
    )
    with (
        patch.object(
            module,
            "choose_with_jev",
            AsyncMock(return_value=DecisionAttempt(answer, charge, "success")),
            create=True,
        ) as choose,
        patch.object(module, "count_jev_outcome") as counted,
    ):
        result = await module.select_template_with_jev(
            meeting_id=uuid4(),
            user_id=uuid4(),
            run_id="meeting-test",
            candidates=[DEFAULT, MEDICAL],
            excerpt="Le médecin examine le traitement.",
            calendar_title="Consultation",
        )
    assert (result.template == MEDICAL) is selected
    # Only an OWNED candidate the gate refused is left for the existing selector to
    # confirm: an abstention or an invented key names no template to compare.
    refused = choice == "c1" and not selected
    assert result.unapplied == (
        UnappliedAnswer(JevUsage.MEETING_TEMPLATE, "template", confidence, str(MEDICAL.ref))
        if refused
        else None
    )
    # The administration sums « concluded » from the registry's words: a template applied
    # is filed under one of them, a choice handed back never is.
    usage, outcome = counted.call_args.args
    assert usage is JevUsage.MEETING_TEMPLATE
    assert (outcome in JEV_USAGES[usage].concluded_outcomes) is selected
    assert result.charge == charge
    question = choose.await_args.kwargs["question"]
    assert set(question.criteria) == {"c0", "c1", "none"}
    assert "For doctors." in question.criteria["c1"]
    assert "builtin:" not in str(question.criteria)
    assert choose.await_args.kwargs["state"]["transcript_excerpt"].startswith("Le médecin")


def test_the_gate_admits_an_owned_candidate_or_names_the_one_it_refused() -> None:
    # The selection and whoever reads an answer after the fact (the requalification of a
    # model version) go through this one reading: it is generic in what a candidate is.
    level = float(gate_defaults(JevUsage.MEETING_TEMPLATE)["template"])
    owned = {"c0": "first", "c1": "second"}

    def attempt(choice: str, confidence: float) -> DecisionAttempt:
        answer = ChoiceAnswer(
            type="choice", choice=choice, confidence=confidence, probabilities={choice: 1.0}
        )
        return DecisionAttempt(answer=answer, outcome="success")

    assert module._gated_candidate(attempt("c1", level), owned) == ("second", None, "success")
    assert module._gated_candidate(attempt("c1", level - 0.01), owned) == (
        None,
        "second",
        "low_confidence",
    )
    # The abstention and an invented key name no owned candidate: nothing to refuse.
    assert module._gated_candidate(attempt("none", 1.0), owned) == (None, None, "no_match")
    assert module._gated_candidate(attempt("invented", 1.0), owned) == (None, None, "no_match")
    # No answer: the attempt's own outcome is what is counted.
    assert module._gated_candidate(DecisionAttempt(outcome="timeout"), owned) == (
        None,
        None,
        "timeout",
    )
    # A level the operation retained is the one judged at, not the declared default.
    strict = DecisionAttempt(
        answer=attempt("c1", level).answer,
        outcome="success",
        thresholds={"template": Decimal("0.99")},
    )
    assert module._gated_candidate(strict, owned) == (None, "second", "low_confidence")


async def test_no_candidates_spends_nothing() -> None:
    with patch.object(module, "choose_with_jev", AsyncMock(), create=True) as choose:
        result = await module.select_template_with_jev(
            meeting_id=uuid4(),
            user_id=uuid4(),
            run_id="meeting-test",
            candidates=[],
            excerpt="x",
            calendar_title=None,
        )
    assert result.template is None and result.charge is None
    choose.assert_not_awaited()
