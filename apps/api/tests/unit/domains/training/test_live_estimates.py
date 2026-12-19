"""Personal-key estimates preserve unknown figures and native provider pricing shapes."""

from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.constants import TRAINING_LIVE_TOKEN_MAX
from src.core.exceptions import BaseAPIException
from src.domains.live.schemas import LiveRates, LiveVendorBill
from src.domains.training.live_usage import apply_vendor_bill, estimate, usage_view
from src.domains.training.live_usage_models import TrainingLiveUsage
from src.domains.training.live_usage_schemas import LiveUsageObservation

pytestmark = pytest.mark.unit


def observation(**changes: int | float) -> LiveUsageObservation:
    """A cumulative provider observation with independently billed modalities."""
    return LiveUsageObservation.model_validate(
        {
            "reports": 1,
            "text_in": 100,
            "audio_in": 200,
            "text_out": 40,
            "audio_out": 50,
            "thoughts": 10,
            "seconds": 90,
            **changes,
        }
    )


@pytest.mark.parametrize(
    "unit,expected",
    [
        ("per_1m_tokens", Decimal("0.00135")),
        ("per_audio_minute", Decimal("1.35")),
        ("per_audio_hour", Decimal("0.0225")),
    ],
)
def test_native_tariffs(unit: str, expected: Decimal) -> None:
    """Token modalities, reasoning and duration use the captured rate once."""
    rates = LiveRates(
        pricing_unit=unit,
        input_unit_price=1,
        output_unit_price=2,
        audio_input_unit_price=4,
        audio_output_unit_price=10,
        usd_eur_rate=0.9,
    )
    assert estimate(rates, observation()) == expected


def test_unreported_tokens_and_missing_audio_tariff_remain_unknown() -> None:
    """An absent provider report or tariff is never a free connection."""
    rates = LiveRates(
        pricing_unit="per_1m_tokens", input_unit_price=1, output_unit_price=2, usd_eur_rate=0.9
    )
    assert estimate(rates, observation(reports=0)) is None
    assert estimate(rates, observation()) is None
    assert estimate(rates, observation(audio_in=0, audio_out=0)) == Decimal("0.00018")


def test_a_cached_token_is_billed_at_the_tariffs_cache_ratio_as_the_page_bills_it() -> None:
    """The mirror of the browser's meter: a cached share costs its modality's rate times
    the tariff's cache ratio (here 5 %, Gemini Live 1's); a page that sends none (an
    older one) is billed as before."""
    rates = LiveRates(
        pricing_unit="per_1m_tokens",
        input_unit_price=1,
        output_unit_price=2,
        audio_input_unit_price=4,
        audio_output_unit_price=10,
        cached_input_unit_price=0.05,
        usd_eur_rate=0.9,
    )
    full = (Decimal(100) * 1 + 200 * 4 + (40 + 10) * 2 + 50 * 10) / Decimal(1_000_000)
    assert estimate(rates, observation()) == full * Decimal("0.9")
    discount = (Decimal(60) * 1 + Decimal(150) * 4) * (Decimal(1) - Decimal("0.05"))
    expected = (full - discount / Decimal(1_000_000)) * Decimal("0.9")
    assert estimate(rates, observation(cached_text_in=60, cached_audio_in=150)) == expected


@pytest.mark.parametrize(
    ("cached", "total"), [("cached_text_in", "text_in"), ("cached_audio_in", "audio_in")]
)
def test_a_cached_share_never_exceeds_its_modality(cached: str, total: str) -> None:
    with pytest.raises(ValidationError):
        observation(**{total: 10, cached: 11})
    assert getattr(observation(**{total: 10, cached: 10}), cached) == 10


@pytest.mark.parametrize("counter", ["text_in", "audio_in", "text_out", "audio_out", "thoughts"])
def test_a_counter_and_its_combined_total_must_fit_storage(counter: str) -> None:
    """Every modality shares the published storage ceiling, with no silent clamp."""
    with pytest.raises(ValidationError):
        observation(**{counter: TRAINING_LIVE_TOKEN_MAX + 1})
    # Each field fits on its own, but the other modalities make the total overflow.
    with pytest.raises(ValidationError):
        observation(**{counter: TRAINING_LIVE_TOKEN_MAX})


@pytest.mark.parametrize("cost", [float("inf"), float("nan"), 10**10])
def test_invalid_vendor_amount_preserves_the_previous_bill(cost: float) -> None:
    """An unusable external amount cannot replace known personal figures."""
    row = TrainingLiveUsage(
        provider="elevenlabs",
        usd_eur_rate=Decimal(1),
        cost_eur=Decimal("0.25"),
        vendor_bill={"provider": "elevenlabs", "cost_usd": 0.25},
    )
    previous = row.vendor_bill
    with pytest.raises((BaseAPIException, ValidationError)):
        apply_vendor_bill(row, LiveVendorBill(provider="elevenlabs", cost_usd=cost))
    assert row.cost_eur == Decimal("0.25") and row.vendor_bill == previous


def _connection(provider: str) -> TrainingLiveUsage:
    return TrainingLiveUsage(
        id=uuid4(), provider=provider, usd_eur_rate=Decimal("0.9"), seconds=0, finalized=True
    )


def test_a_vendor_that_states_the_llms_share_alone_gives_tokens_and_a_partial_cost() -> None:
    """25 Nov 2026: the screen said « tokens not reported, cost unavailable » of sessions whose
    vendor stated the model's tokens and what it billed for them. The voice's share stays
    unstated: the cost is the model's alone, and the line says so."""
    row = _connection("fishaudio")
    bill = LiveVendorBill(
        provider="fishaudio", llm_tokens=37_498, llm_cost_usd=0.0250838, duration_seconds=153
    )

    apply_vendor_bill(row, bill)
    shown = usage_view(row)

    assert (shown.tokens, shown.seconds, shown.cost_partial) == (37_498, 153, True)
    assert shown.cost_eur == Decimal("0.0250838") * Decimal("0.9")


def test_a_vendor_that_states_its_total_is_not_partial() -> None:
    row = _connection("elevenlabs")
    bill = LiveVendorBill(
        provider="elevenlabs", cost_usd=0.0248, llm_tokens=1_306, llm_cost_usd=0.0023
    )

    apply_vendor_bill(row, bill)
    shown = usage_view(row)

    # The total, never the share beside it.
    assert shown.cost_eur == Decimal("0.0248") * Decimal("0.9")
    assert (shown.tokens, shown.cost_partial) == (1_306, False)


def test_a_bill_without_figures_leaves_the_line_as_it_was() -> None:
    """A bill kept before the tokens were read states a duration and nothing else."""
    row = _connection("fishaudio")

    apply_vendor_bill(row, LiveVendorBill(provider="fishaudio", duration_seconds=25))
    shown = usage_view(row)

    assert (shown.tokens, shown.cost_eur, shown.cost_partial, shown.seconds) == (
        None,
        None,
        False,
        25,
    )
    # A count no column can hold is not kept.
    apply_vendor_bill(
        row, LiveVendorBill(provider="fishaudio", llm_tokens=TRAINING_LIVE_TOKEN_MAX + 1)
    )
    assert row.tokens is None
