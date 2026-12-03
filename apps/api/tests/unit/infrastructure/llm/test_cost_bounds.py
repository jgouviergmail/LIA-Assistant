"""Independent arithmetic oracles for the shared admission bound."""

from decimal import Decimal
from itertools import product

import pytest

from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.proactive_discussions import finance_permit
from src.infrastructure.cache.pricing_cache import CachedModelPrice
from src.infrastructure.llm.cost_bounds import token_cost_bound

pytestmark = pytest.mark.unit


def test_extraction_preserves_all_archived_discussion_tariffs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The independent oracle predates extraction; no production formula builds expectations."""
    cases = 0
    for inp, out, write, tokens, cap, slot in product(
        (0.1, 1.0), (0.4, 5.0), (1.0, 1.25, 2.0), (0, 100, 10000), (1, 4096), (False, True)
    ):
        price = CachedModelPrice(
            inp,
            out,
            inp,
            cache_write_multiplier=write,
            time_slots=(
                [{"input_unit_price": inp * 2, "output_unit_price": out * 3}] if slot else None
            ),
        )
        monkeypatch.setattr(
            finance_permit, "get_cached_model_price", lambda model, value=price: value
        )
        config = LLM_DEFAULTS["discussion_decision"].model_copy(update={"max_tokens": cap})
        expected = (
            (
                Decimal(str(inp * (2 if slot else 1))) * tokens * Decimal(str(write))
                + Decimal(str(out * (3 if slot else 1))) * cap
            )
            / Decimal(1_000_000)
            * Decimal("1.25")
        )
        assert finance_permit.upper_model_cost(config, tokens) == expected
        cases += 1
    assert cases == 144


def test_long_cache_reservation_covers_the_invoice() -> None:
    result = token_cost_bound(
        input_rate=Decimal(1),
        output_rate=Decimal(0),
        input_tokens=100_000,
        output_tokens=1,
        cache_write_multiplier=Decimal(2),
        margin=Decimal("1.25"),
    )
    assert result == Decimal("0.25")
    assert result >= Decimal("0.20")


@pytest.mark.parametrize("bad", [Decimal("NaN"), Decimal("Infinity"), Decimal("-1")])
def test_unbounded_or_negative_tariff_is_refused(bad: Decimal) -> None:
    with pytest.raises(ValueError):
        token_cost_bound(
            input_rate=bad,
            output_rate=Decimal(1),
            input_tokens=100,
            output_tokens=10,
            cache_write_multiplier=Decimal(1),
            margin=Decimal("1.25"),
        )


def test_invalid_token_count_or_discount_cannot_under_reserve() -> None:
    for tokens, write, margin in ((-1, "1", "1.25"), (10, ".5", "1.25"), (10, "1", ".5")):
        with pytest.raises(ValueError):
            token_cost_bound(
                input_rate=Decimal(1),
                output_rate=Decimal(1),
                input_tokens=tokens,
                output_tokens=10,
                cache_write_multiplier=Decimal(write),
                margin=Decimal(margin),
            )
