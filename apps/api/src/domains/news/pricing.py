"""News holds, priced on the native immutable pricing snapshot at its most expensive tariff."""

import hashlib
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.config import settings
from src.core.llm_utils import resolve_priced_name
from src.domains.news.errors import NewsError, refuse
from src.domains.news.job_state import NewsCallPlan, NewsUnit
from src.infrastructure.cache.pricing_cache import CachedModelPrice, capture_pricing_snapshot
from src.infrastructure.llm.cost_bounds import token_cost_bound


class _Rate(BaseModel):
    """Only finite nonnegative tariff facts may reserve a model call."""

    model_config = ConfigDict(allow_inf_nan=False)
    input_unit_price: Decimal = Field(ge=0, description="Published input rate per million tokens")
    output_unit_price: Decimal = Field(ge=0, description="Published output rate per million tokens")


@dataclass(frozen=True, slots=True)
class NewsPrice:
    """Each amount is rounded upward to the exact precision of its SQL column."""

    amounts: tuple[Decimal, ...]
    digest: str


def _tariff_bounds(price: CachedModelPrice) -> tuple[Decimal, Decimal, Decimal]:
    """The most expensive published time slot and cache lifetime, without a timing assumption."""
    rates = [
        _Rate(
            input_unit_price=Decimal(str(price.input_unit_price)),
            output_unit_price=Decimal(str(price.output_unit_price)),
        )
    ]
    rates.extend(_Rate.model_validate(slot) for slot in price.time_slots or ())
    multipliers = tuple(
        Decimal(str(value))
        for value in (price.cache_write_multiplier, price.cache_write_extended_multiplier)
        if value is not None
    )
    if any(not value.is_finite() or value < 1 for value in multipliers):
        raise ValueError("invalid_news_cache_tariff")
    return (
        max(rate.input_unit_price for rate in rates),
        max(rate.output_unit_price for rate in rates),
        max(multipliers),
    )


def _held_tokens(unit: NewsUnit, output_allowance: int) -> tuple[int, int]:
    """What a unit's hold is sized on: its request as read, and an answer as long as it.

    A hold says what a request is expected to cost at most, not what its slot could write:
    an act writes what it draws from its request, and the slot's output allowance is the
    ceiling of the call, never the size of its hold. Measured on an instance's paid acts
    (2026-12-02, ADR-402 amendment (g)): no answer, thinking included, reached three
    quarters of its request, while a hold sized on the whole allowance stood fifteen to two
    hundred times above what was billed. The invoice replaces the hold whatever it says: a
    call that costs more is recorded at its cost, and the next one is admitted against it.

    Args:
        unit: The frozen unit.
        output_allowance: The slot's configured output allowance, thinking included.

    Returns:
        The input and output tokens the hold is priced on. A plan frozen before requests
        were read natively keeps the conservative figures it was admitted with.
    """
    if unit.reading_tokens is None:
        return unit.input_tokens, output_allowance
    return unit.reading_tokens, min(output_allowance, unit.reading_tokens)


def price_plan(plan: NewsCallPlan) -> NewsPrice:
    """Size the hold of every unit of a plan, refusing missing prices or currency rates."""
    if plan.config is None:
        return NewsPrice((), "")
    snapshot = capture_pricing_snapshot()
    name = resolve_priced_name(plan.config.model, snapshot.models.__contains__)
    price = snapshot.models.get(name) if name is not None else None
    if price is None or price.pricing_unit != "per_1m_tokens":
        refuse(NewsError.PRICE_UNAVAILABLE, 409)
    try:
        incoming, outgoing, write = _tariff_bounds(price)
        fx = Decimal(str(snapshot.usd_eur_rate))
        if not fx.is_finite() or fx <= 0:
            raise ValueError("invalid_news_tariff")
        held = tuple(_held_tokens(unit, plan.config.max_tokens) for unit in plan.units)
        amounts = tuple(
            (
                token_cost_bound(
                    input_rate=incoming,
                    output_rate=outgoing,
                    input_tokens=reading,
                    output_tokens=writing,
                    cache_write_multiplier=write,
                    margin=settings.news_cost_margin,
                )
                * fx
            ).quantize(Decimal("0.000000000001"), rounding=ROUND_CEILING)
            for reading, writing in held
        )
    except ValueError, ValidationError, ArithmeticError:
        refuse(NewsError.PRICE_UNAVAILABLE, 409)
    digest = hashlib.sha256(
        f"{price.to_json()}:{fx}:{settings.news_cost_margin}".encode()
    ).hexdigest()
    return NewsPrice(amounts, digest)
