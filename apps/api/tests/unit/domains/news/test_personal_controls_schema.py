"""Personal choices reject malformed amounts and publish every accepted boundary."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.core.config import settings
from src.core.constants import (
    NEWS_ACCOUNT_DAILY_EUR_MAX,
    NEWS_RETENTION_DAYS_MAX,
    NEWS_SWEEP_SECONDS_MAX,
    NEWS_SWEEP_SECONDS_MIN,
    NEWS_TOPICS_MAX_BOUND,
)
from src.domains.news.limits import read_limits
from src.domains.news.preferences import effective_preferences
from src.domains.news.schemas import NewsPreferencesPatch

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "field, lower, upper",
    [
        ("topics_max", 1, NEWS_TOPICS_MAX_BOUND),
        ("retention_days", 1, NEWS_RETENTION_DAYS_MAX),
        ("tombstone_days", 1, NEWS_RETENTION_DAYS_MAX),
        ("sweep_seconds", NEWS_SWEEP_SECONDS_MIN, NEWS_SWEEP_SECONDS_MAX),
    ],
)
def test_integer_choices_are_bounded_and_do_not_coerce_boolean_or_fraction(
    field: str,
    lower: int,
    upper: int,
) -> None:
    for accepted in (lower, upper):
        assert (
            NewsPreferencesPatch.model_validate({field: accepted}).model_dump()[field] == accepted
        )
    for rejected in (lower - 1, upper + 1, True, 1.5, None, "12"):
        with pytest.raises(ValidationError):
            NewsPreferencesPatch.model_validate({field: rejected})


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-0.01", "10000000000", "0.00000000001"])
def test_the_allowance_must_be_finite_nonnegative_and_exactly_storable(amount: str) -> None:
    with pytest.raises(ValidationError):
        NewsPreferencesPatch.model_validate({"account_daily_eur": amount})


def test_budget_zero_and_exact_decimal_choices_survive_the_wire() -> None:
    for amount in (Decimal(0), Decimal("0.10"), Decimal(NEWS_ACCOUNT_DAILY_EUR_MAX)):
        patch = NewsPreferencesPatch(account_daily_eur=amount)
        assert (
            NewsPreferencesPatch.model_validate_json(patch.model_dump_json()).account_daily_eur
            == amount
        )
    published = read_limits(effective_preferences(None), labelling=False)
    assert published.labelling is False
    assert published.labelling_daily_articles == settings.news_labelling_daily_max
    assert published.topics_max_bound == NEWS_TOPICS_MAX_BOUND
    assert published.retention_max_days == NEWS_RETENTION_DAYS_MAX
    assert published.sweep_min_seconds == NEWS_SWEEP_SECONDS_MIN
    assert published.sweep_max_seconds == NEWS_SWEEP_SECONDS_MAX
    assert published.account_daily_max_eur == Decimal(NEWS_ACCOUNT_DAILY_EUR_MAX)
