"""Persist indicative personal consumption without entering platform accounting."""

from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    TRAINING_LIVE_COST_PRECISION,
    TRAINING_LIVE_COST_SCALE,
    TRAINING_LIVE_TOKEN_MAX,
)
from src.core.conversation_execution import ExecutionPhase
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.domains.conversations.live_models import LiveReservation
from src.domains.live.pricing import cache_ratio
from src.domains.live.schemas import LiveRates, LiveVendorBill
from src.domains.training.errors import refuse
from src.domains.training.live_usage_models import TrainingLiveUsage
from src.domains.training.live_usage_schemas import LiveUsageObservation, PersonalLiveUsage
from src.domains.training.models import TrainingAttempt, TrainingSavedOutcome


def usage_view(row: TrainingLiveUsage) -> PersonalLiveUsage:
    """Project only the counters the history needs, without provider resource identities."""
    return PersonalLiveUsage(
        session_id=row.id,
        provider=row.provider,
        tokens=row.tokens,
        cost_eur=row.cost_eur,
        cost_partial=_states_a_share_alone(row.vendor_bill),
        seconds=row.seconds,
        finalized=row.finalized,
    )


def _states_a_share_alone(bill: object) -> bool:
    """Whether a kept vendor bill prices the LLM's share and gives no total."""
    return (
        isinstance(bill, dict)
        and bill.get("cost_usd") is None
        and bill.get("llm_cost_usd") is not None
    )


async def owned_usage(
    db: AsyncSession, owner: UUID, identity: UUID, *, lock: bool = False
) -> TrainingLiveUsage | None:
    """Return this account's observation; old connections may predate durable usage."""
    query = select(TrainingLiveUsage).where(
        TrainingLiveUsage.id == identity, TrainingLiveUsage.user_id == owner
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row: TrainingLiveUsage | None = await db.scalar(query)
    return row


def estimate(rates: LiveRates, observation: LiveUsageObservation) -> Decimal | None:
    """Mirror the native indicative meter using the tariff captured at opening.

    A token read from the provider's cache is billed at its modality's rate times
    the tariff's cache ratio (``live/pricing.cache_ratio``), as the browser bills it.
    """
    price = Decimal(str(rates.input_unit_price))
    if rates.pricing_unit == "per_1m_tokens":
        if observation.reports == 0:
            return None
        if (observation.audio_in or observation.audio_out) and (
            rates.audio_input_unit_price is None or rates.audio_output_unit_price is None
        ):
            return None
        audio_price = Decimal(str(rates.audio_input_unit_price or 0))
        cache_discount = Decimal(1) - Decimal(str(cache_ratio(rates)))
        usd = (
            observation.text_in * price
            + observation.audio_in * audio_price
            + (observation.text_out + observation.thoughts) * Decimal(str(rates.output_unit_price))
            + observation.audio_out * Decimal(str(rates.audio_output_unit_price or 0))
            - (observation.cached_text_in * price + observation.cached_audio_in * audio_price)
            * cache_discount
        ) / Decimal(1_000_000)
    elif rates.pricing_unit in {"per_audio_minute", "per_audio_hour"}:
        usd = (
            Decimal(str(observation.seconds))
            * price
            / (60 if rates.pricing_unit == "per_audio_minute" else 3600)
        )
    else:
        return None
    return usd * Decimal(str(rates.usd_eur_rate))


async def record_observation(
    db: AsyncSession,
    owner: UUID,
    identity: UUID,
    generation: int,
    observation: LiveUsageObservation | None,
    *,
    finalized: bool = False,
    conversation_id: str | None = None,
) -> TrainingLiveUsage | None:
    """Merge cumulative facts under a row lock, safe against retries and late frames."""
    row = await owned_usage(db, owner, identity, lock=True)
    if row is None:
        return None
    check_resource_ownership_by_user_id(row, owner, "training_live_usage", hide_existence=True)
    if row.generation != generation:
        refuse("training_live_unavailable", 404)
    if conversation_id is not None:
        if row.provider_conversation_id not in {None, conversation_id}:
            refuse("training_revision_conflict")
    if observation is not None and (not row.finalized or finalized):
        _apply_observation(row, observation)
    if conversation_id is not None:
        row.provider_conversation_id = conversation_id
    row.finalized = row.finalized or finalized
    if row.vendor_bill is not None:
        apply_vendor_bill(row, LiveVendorBill.model_validate(row.vendor_bill))
    await db.flush()
    return row


def _apply_observation(row: TrainingLiveUsage, observation: LiveUsageObservation) -> None:
    """Merge a cumulative meter and price it from this connection's captured tariff."""
    previous = LiveUsageObservation.model_validate(row.observation) if row.observation else None
    values = observation.model_dump()
    if previous is not None:
        stored = previous.model_dump()
        values = {key: max(value, stored[key]) for key, value in values.items()}
    try:
        merged = LiveUsageObservation.model_validate(values)
    except ValidationError:
        refuse("training_live_usage_invalid", 422)
    rates = LiveRates.model_validate(row.rates) if row.rates is not None else None
    cost = estimate(rates, merged) if rates is not None else None
    _require_storable_cost(cost)
    row.observation = merged.model_dump(mode="json")
    row.seconds = merged.seconds
    if rates is not None:
        row.cost_eur = cost
        if rates.pricing_unit == "per_1m_tokens" and merged.reports > 0:
            row.tokens = merged.token_total


def _require_storable_cost(cost: Decimal | None) -> None:
    """Refuse overflow before mutating a meter; PostgreSQL rounds ties away from zero."""
    if cost is None:
        return
    limit = Decimal(10) ** (TRAINING_LIVE_COST_PRECISION - TRAINING_LIVE_COST_SCALE)
    rounding_half = Decimal(5).scaleb(-TRAINING_LIVE_COST_SCALE - 1)
    if not cost.is_finite() or cost < 0 or cost >= limit - rounding_half:
        refuse("training_live_usage_invalid", 422)


def apply_vendor_bill(row: TrainingLiveUsage, bill: LiveVendorBill) -> None:
    """Keep a verified provider answer; an unavailable retry never erases it.

    The cost is the vendor's total where it states one, else the LLM's share
    alone, which the view then says is partial. The tokens are the LLM's, as
    the vendor counts them: an agent-bound session has no meter of its own.
    """
    if bill.provider != row.provider:
        raise ValueError("Personal Live bill provider mismatch")
    stated = bill.cost_usd if bill.cost_usd is not None else bill.llm_cost_usd
    cost = Decimal(str(stated)) * row.usd_eur_rate if stated is not None else None
    _require_storable_cost(cost)
    row.vendor_bill = bill.model_dump(mode="json")
    if cost is not None:
        row.cost_eur = cost
    if bill.llm_tokens is not None and bill.llm_tokens <= TRAINING_LIVE_TOKEN_MAX:
        row.tokens = bill.llm_tokens
    if bill.duration_seconds is not None:
        row.seconds = bill.duration_seconds


async def read_personal_usage(
    db: AsyncSession, owner: UUID, attempts: Sequence[UUID]
) -> dict[UUID, list[PersonalLiveUsage]]:
    """Read every connection of authorized repetitions, including retained selections."""
    result: dict[UUID, list[PersonalLiveUsage]] = {identity: [] for identity in attempts}
    if not attempts:
        return result
    rows = await db.scalars(
        select(TrainingLiveUsage)
        .where(
            TrainingLiveUsage.user_id == owner,
            TrainingLiveUsage.attempt_id.in_(attempts),
        )
        .order_by(TrainingLiveUsage.created_at, TrainingLiveUsage.id)
    )
    for row in rows:
        result[row.attempt_id].append(usage_view(row))
    # Older or interrupted openings have no saved meter. State that absence instead of zero.
    missing = await db.scalars(
        select(LiveReservation)
        .where(
            LiveReservation.user_id == owner,
            LiveReservation.attempt_id.in_(attempts),
            ~select(TrainingLiveUsage.id)
            .where(
                TrainingLiveUsage.user_id == owner,
                TrainingLiveUsage.attempt_id == LiveReservation.attempt_id,
                TrainingLiveUsage.generation == LiveReservation.generation,
            )
            .exists(),
        )
        .order_by(LiveReservation.created_at, LiveReservation.id)
    )
    for reservation in missing:
        if reservation.attempt_id is not None:
            result[reservation.attempt_id].append(
                PersonalLiveUsage(
                    session_id=UUID(reservation.stream_id),
                    provider="unknown",
                    tokens=None,
                    cost_eur=None,
                    seconds=0,
                    finalized=reservation.phase == ExecutionPhase.CLOSED,
                )
            )
    return result


async def purge_unreferenced_usage(db: AsyncSession, owner: UUID, attempts: Sequence[UUID]) -> None:
    """Erase personal figures when neither a repetition nor a retained selection keeps them.

    Called under the native account fence in the same transaction as history erasure.
    Operational reservations and platform accounting retain their separate lifetimes.
    """
    await db.flush()
    await db.execute(
        delete(TrainingLiveUsage).where(
            TrainingLiveUsage.user_id == owner,
            TrainingLiveUsage.attempt_id.in_(attempts),
            ~select(TrainingAttempt.id)
            .where(
                TrainingAttempt.user_id == owner,
                TrainingAttempt.id == TrainingLiveUsage.attempt_id,
            )
            .exists(),
            ~select(TrainingSavedOutcome.id)
            .where(
                TrainingSavedOutcome.user_id == owner,
                TrainingSavedOutcome.origin_attempt_ref == TrainingLiveUsage.attempt_id,
            )
            .exists(),
        )
    )
