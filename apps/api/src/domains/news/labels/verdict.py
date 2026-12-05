"""What a decision provider's answer says of one article; pure, no provider and no database."""

from dataclasses import dataclass
from typing import Final

from src.domains.llm_config.jev_gates import gate_passes
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.news.categories import JUDGED_CATEGORIES, NewsCategory
from src.domains.news.labels.conditions import COMMERCIAL_CONDITION, NEWS_CONDITIONS
from src.infrastructure.llm.decision_types import DecisionAttempt

USAGE: Final = JevUsage.NEWS_CATEGORIES
#: Where a judgement is billed in the usage ledger: the usage's slot, never the usage's own
#: name (the one spelling the decision door writes). Read by the day's usage and the allowance.
JUDGED_AS: Final = JEV_USAGES[USAGE].llm_type
CATEGORY_GATE: Final = "category"
COMMERCIAL_GATE: Final = "commercial"
#: A probability is about the condition HOLDING: from one half up it leans towards yes.
_HOLDS_FROM: Final = 0.5


@dataclass(frozen=True, slots=True)
class LabelVerdict:
    """An article's categories, in the order a reader is offered them, and its advertising."""

    categories: tuple[NewsCategory, ...]
    commercial: bool


def holds(attempt: DecisionAttempt, key: str, gate: str) -> bool:
    """Whether one condition is judged to HOLD: decided at its margin, and leaning yes.

    An answer inside the margin is undecided, and undecided never holds: an article is
    filed under a category, or set aside as advertising, on a decided answer alone.

    Args:
        attempt: A successful attempt that answered ``key``.
        key: The condition's question key.
        gate: The gate that judges it.

    Returns:
        True only when the condition is judged to hold.
    """
    probability = attempt.nouls[key].noul
    return gate_passes(attempt.thresholds, USAGE, gate, probability) and (
        probability >= _HOLDS_FROM
    )


def read_verdict(attempt: DecisionAttempt) -> LabelVerdict | None:
    """The verdict an attempt gives, at the thresholds its operation froze.

    Args:
        attempt: The decision provider's attempt for ONE article.

    Returns:
        The verdict, « misc » alone when no category condition holds; ``None`` unless every
        condition was answered: a partial answer files nothing.
    """
    if attempt.outcome != "success" or set(attempt.nouls) != set(NEWS_CONDITIONS):
        return None
    categories = tuple(
        category for category in JUDGED_CATEGORIES if holds(attempt, category.value, CATEGORY_GATE)
    )
    return LabelVerdict(
        categories=categories or (NewsCategory.MISC,),
        commercial=holds(attempt, COMMERCIAL_CONDITION, COMMERCIAL_GATE),
    )
