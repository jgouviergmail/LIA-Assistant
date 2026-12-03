"""News reservations use the native tariff name and never a guessed zero price."""

from decimal import Decimal

import pytest

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.llm_utils import normalize_model_name
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.news.job_state import NewsCallPlan, NewsUnit
from src.domains.news.pricing import price_plan
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData

pytestmark = pytest.mark.unit


def test_dated_name_inherits_base_tariff_but_exact_tariff_always_wins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configured = LLM_DEFAULTS["discussion_decision"]
    base = normalize_model_name(configured.model)
    model = f"{base}-2025-04-14"
    config = configured.model_copy(update={"model": model})
    plan = NewsCallPlan(
        config=config, units=(NewsUnit(system="fixture", user="fixture", input_tokens=1000),)
    )
    snapshot = PricingCacheData({base: CachedModelPrice(1.0, 0.0, 1.0)}, 1.0, 0.0)
    monkeypatch.setattr(pricing_cache, "_local_cache", snapshot)
    inherited = price_plan(plan)
    assert inherited.amounts[0] > Decimal(0)
    snapshot.models[model] = CachedModelPrice(2.0, 0.0, 1.0)
    assert price_plan(plan).amounts[0] == 2 * inherited.amounts[0]
    snapshot.models.clear()
    with pytest.raises(BaseAPIException):
        price_plan(plan)


def test_a_hold_is_sized_on_what_the_request_reads_never_on_what_the_slot_could_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configured = LLM_DEFAULTS["discussion_decision"]
    model = normalize_model_name(configured.model)
    allowance = 50_000
    config = configured.model_copy(update={"model": model, "max_tokens": allowance})
    # One unit of input price, four of output, no cache surcharge, one dollar for one euro.
    tariff = CachedModelPrice(
        input_unit_price=1.0, output_unit_price=4.0, cached_input_unit_price=1.0
    )
    monkeypatch.setattr(pricing_cache, "_local_cache", PricingCacheData({model: tariff}, 1.0, 0.0))

    def held(**unit: int) -> Decimal:
        plan = NewsCallPlan(
            config=config, units=(NewsUnit(system="fixture", user="fixture", **unit),)
        )
        return price_plan(plan).amounts[0]

    margin = settings.news_cost_margin
    million = Decimal(1_000_000)
    # Read natively: the request as read, and an answer as long as it.
    assert held(input_tokens=9_000, reading_tokens=2_000) == (
        (2_000 * 1 + 2_000 * 4) / million * margin
    )
    # A request longer than the allowance is still held on the allowance at most.
    assert held(input_tokens=90_000, reading_tokens=80_000) == (
        (80_000 * 1 + allowance * 4) / million * margin
    )
    # A plan frozen before requests were read natively keeps what it was admitted with.
    assert held(input_tokens=9_000) == (9_000 * 1 + allowance * 4) / million * margin
    assert held(input_tokens=9_000) > 20 * held(input_tokens=9_000, reading_tokens=2_000)
