"""The shared qualification of a yes/no condition: how answers are read against a corpus.

No provider is asked here. What must hold: a verdict is the production one (the margin the
operation froze, either side of one half), a wrong verdict and an undecided one are never
confused, the held-out split is held to its acceptance, and the corpora declare both
classes in the six languages they claim.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from scripts.interests.measure_story_repeat import noul_cases
from scripts.interests.story_repeat_corpus import STORY_CASES
from scripts.jev_qualification import (
    Acceptance,
    Draw,
    NoulCase,
    Split,
    failed_criteria,
    read_verdict,
    summarize,
)
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer, NoulQuestion

pytestmark = pytest.mark.unit

USAGE = JevUsage.STORY_REPEAT
SNAPSHOT = JevSnapshot(True, "ready", None, {"repeat": Decimal("0.30")})
QUESTION = NoulQuestion.model_validate(
    {"instructions": "It holds.", "criteria": {"true": "It does.", "false": "It does not."}}
)


def _case(case_id: str, present: bool, split: Split = "holdout") -> NoulCase:
    return NoulCase(case_id, split, "en", present, {}, "story1", QUESTION)


def _draw(case_id: str, probability: float | None, verdict: bool | None, number: int = 0) -> Draw:
    return Draw(case_id, number, "success", probability, verdict, 0.0)


@pytest.mark.parametrize(
    ("probability", "verdict"),
    [
        (0.93, True),
        (0.70, True),
        (0.69, None),
        (0.5, None),
        (0.31, None),
        (0.30, False),
        (0.0, False),
    ],
)
def test_a_verdict_is_the_production_one(probability: float, verdict: bool | None) -> None:
    attempt = DecisionAttempt(
        outcome="success", nouls={"story1": NoulAnswer(type="noul", noul=probability)}
    )
    assert read_verdict(SNAPSHOT, USAGE, "repeat", attempt, "story1") == (probability, verdict)


def test_an_attempt_without_an_answer_settles_nothing() -> None:
    failed = DecisionAttempt(outcome="timeout")
    assert read_verdict(SNAPSHOT, USAGE, "repeat", failed, "story1") == (None, None)


def test_a_wrong_verdict_an_undecided_one_and_a_moving_one_are_told_apart() -> None:
    cases = [_case("yes", True), _case("no", False)]
    reports = summarize(
        [
            _draw("yes", 0.95, True),
            _draw("yes", 0.12, False, 1),  # settled on the wrong side
            _draw("no", 0.40, None),  # undecided: no error
            _draw("no", 0.05, False, 1),
        ],
        cases,
    )
    report = reports["holdout"]
    assert report.wrong == [("yes", 0.12)]
    assert (report.draws, report.undecided) == (4, 1)
    assert (report.lowest_present, report.highest_absent) == (0.12, 0.40)
    assert report.unstable == ["no", "yes"]


def test_the_acceptance_reads_the_held_out_split_alone() -> None:
    cases = [_case("c", True, "calibration"), _case("h1", True), _case("h2", False)]
    acceptance = Acceptance(max_wrong=0, max_undecided_share=0.5)
    wrong_on_calibration = summarize(
        [_draw("c", 0.1, False), _draw("h1", 0.9, True), _draw("h2", 0.4, None)], cases
    )
    assert failed_criteria(wrong_on_calibration, acceptance) == []

    wrong_on_holdout = summarize([_draw("h1", 0.1, False), _draw("h2", None, None)], cases)
    assert len(failed_criteria(wrong_on_holdout, acceptance)) == 1
    both = summarize([_draw("h1", 0.1, False), _draw("h2", None, None)], cases)
    assert len(failed_criteria(both, Acceptance(max_wrong=0, max_undecided_share=0.0))) == 2
    # A run that asked the calibration alone has nothing to accept.
    assert failed_criteria(summarize([_draw("c", 0.1, False)], cases), acceptance) == []


def test_the_story_corpus_is_what_the_observation_would_send() -> None:
    asked = noul_cases()
    assert len({case.case_id for case in STORY_CASES}) == len(STORY_CASES) == len(asked)
    for split in ("calibration", "holdout"):
        chosen = [case for case in STORY_CASES if case.split == split]
        assert {case.repeat for case in chosen} == {True, False}, split
        assert {case.lang for case in chosen} == {"en", "fr", "de", "es", "it", "zh"}, split
    for case, source in zip(asked, STORY_CASES, strict=True):
        assert case.present is source.repeat
        assert set(case.state) == {"already_told", "stories"}
        assert f"`stories.{case.question_key}`" in str(case.question.instructions)
