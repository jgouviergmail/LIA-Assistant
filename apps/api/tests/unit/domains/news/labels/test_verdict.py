"""A verdict is read from a complete, decided answer, at the thresholds the operation froze."""

from decimal import Decimal

import pytest

from src.domains.llm_config.jev_gates import gate_defaults
from src.domains.news.categories import NewsCategory
from src.domains.news.labels.conditions import COMMERCIAL_CONDITION, NEWS_CONDITIONS
from src.domains.news.labels.verdict import (
    CATEGORY_GATE,
    COMMERCIAL_GATE,
    USAGE,
    LabelVerdict,
    read_verdict,
)
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer

pytestmark = pytest.mark.unit

_DEFAULTS = gate_defaults(USAGE)
#: The lowest probability a condition holds from, at each gate's shipped margin.
_CATEGORY_FROM = float(1 - _DEFAULTS[CATEGORY_GATE])
_COMMERCIAL_FROM = float(1 - _DEFAULTS[COMMERCIAL_GATE])
_STEP = 0.01


def _attempt(
    scores: dict[str, float],
    *,
    outcome: str = "success",
    thresholds: dict[str, Decimal] | None = None,
) -> DecisionAttempt:
    """An answer to every condition: ``scores`` where given, a clear no elsewhere."""
    nouls = {key: NoulAnswer(type="noul", noul=scores.get(key, 0.0)) for key in NEWS_CONDITIONS}
    return DecisionAttempt(outcome=outcome, nouls=nouls, thresholds=thresholds or {})


def test_an_article_is_filed_under_every_category_that_holds_in_reading_order() -> None:
    verdict = read_verdict(_attempt({"sport": 0.97, "international": _CATEGORY_FROM, "news": 0.9}))

    assert verdict == LabelVerdict(
        categories=(NewsCategory.NEWS, NewsCategory.INTERNATIONAL, NewsCategory.SPORT),
        commercial=False,
    )


def test_an_answer_inside_the_margin_files_nothing() -> None:
    """Undecided is not a yes: just under the gate, the article is not filed there."""
    verdict = read_verdict(_attempt({"politics": _CATEGORY_FROM - _STEP, "economy": 0.99}))

    assert verdict is not None
    assert verdict.categories == (NewsCategory.ECONOMY,)


def test_what_no_condition_holds_is_the_remainder_never_nothing() -> None:
    verdict = read_verdict(_attempt({}))

    assert verdict == LabelVerdict(categories=(NewsCategory.MISC,), commercial=False)


def test_advertising_is_judged_apart_and_keeps_what_the_article_is_about() -> None:
    advert = read_verdict(_attempt({COMMERCIAL_CONDITION: _COMMERCIAL_FROM, "technology": 0.9}))
    editorial = read_verdict(_attempt({COMMERCIAL_CONDITION: _COMMERCIAL_FROM - _STEP}))

    assert advert == LabelVerdict(categories=(NewsCategory.TECHNOLOGY,), commercial=True)
    assert editorial is not None and editorial.commercial is False


def test_a_threshold_the_operation_froze_decides_not_the_shipped_one() -> None:
    """ADR-374: an administrator's stricter margin reaches the verdict."""
    strict = {CATEGORY_GATE: Decimal("0.05"), COMMERCIAL_GATE: Decimal("0.10")}
    scores = {"health": 0.9, COMMERCIAL_CONDITION: 0.8}

    shipped = read_verdict(_attempt(scores))
    moved = read_verdict(_attempt(scores, thresholds=strict))

    assert shipped == LabelVerdict(categories=(NewsCategory.HEALTH,), commercial=True)
    assert moved == LabelVerdict(categories=(NewsCategory.MISC,), commercial=False)


@pytest.mark.parametrize("outcome", ["timeout", "invalid_response", "quota_exceeded", "disabled"])
def test_an_attempt_that_did_not_succeed_gives_no_verdict(outcome: str) -> None:
    assert read_verdict(_attempt({"sport": 0.99}, outcome=outcome)) is None


def test_a_partial_answer_gives_no_verdict() -> None:
    """One condition left unanswered: nothing is filed, least of all « misc »."""
    attempt = _attempt({"sport": 0.99})
    partial = DecisionAttempt(
        outcome="success",
        nouls={key: answer for key, answer in attempt.nouls.items() if key != "health"},
    )

    assert read_verdict(partial) is None
