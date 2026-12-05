"""
Pricing Cache Service for LLM cost estimation in callbacks.

Provides an in-memory cache of LLM pricing data that can be read synchronously
in LangChain callbacks without requiring DB access (avoiding asyncio event loop issues).

Architecture (ADR-063):
    DB (LLMModelPricing) → PricingCacheService.refresh_from_database → the
    worker's in-memory cache (read synchronously in callbacks) + a blob in Redis
    the other workers adopt on a cross-worker invalidation, or at startup when
    the database cannot answer.

Usage:
    # At startup (async context)
    await refresh_pricing_cache()

    # In callbacks (sync-safe)
    cost = get_cached_cost("gpt-4.1-mini", 1000, 500, 200)

Reference: ADR-039-Cost-Optimization-Token-Management.md
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import structlog
from prometheus_client import Counter

from src.core.config import settings
from src.core.constants import (
    PROMPT_CACHE_EXTENDED_WRITE_MULTIPLIER,
    PROMPT_CACHE_WRITE_MULTIPLIER,
    REDIS_KEY_PRICING_CACHE,
    SUPPORTED_CURRENCIES,
)
from src.core.llm_utils import normalize_model_name, resolve_priced_name
from src.domains.llm.pricing_time_slots import find_active_slot

# Currency constants (LLM pricing is in USD, with optional conversion to EUR)
# Extracted from SUPPORTED_CURRENCIES to ensure type safety and consistency
_CURRENCY_USD = SUPPORTED_CURRENCIES[0]  # "USD"
_CURRENCY_EUR = SUPPORTED_CURRENCIES[1]  # "EUR"

#: The pricing unit the two token doors price; audio units have their own door.
_PER_1M_TOKENS = "per_1m_tokens"

#: The providers whose prompt-cache writes LIA bills above the input price, and
#: by how much (pricing pages, 2026-09-23). Anthropic's 5-minute write is 1.25x
#: on every Claude model. OpenAI's is 1.25x on GPT-5.6 and GPT-6 and free before
#: them -- and only those two generations REPORT a write: on a repeated prefix,
#: eleven earlier models answered ``cache_write_tokens: 0`` and gpt-4o-mini, on
#: Chat Completions, no such field (measured the same day), so the provider's
#: rule prices exactly the writes it can meet (ADR-306). DashScope's explicit
#: cache writes at 125 % too; LIA marks it on the Qwen models that have no
#: implicit cache, and the others report no write (ADR-309).
_CACHE_WRITE_MULTIPLIERS: dict[str, float] = {
    "anthropic": PROMPT_CACHE_WRITE_MULTIPLIER,
    "openai": PROMPT_CACHE_WRITE_MULTIPLIER,
    "qwen": PROMPT_CACHE_WRITE_MULTIPLIER,
}

#: The providers that offer an EXTENDED cache lifetime, and its write rate
#: (ADR-362): Claude's one hour, 2x on every Claude model. A provider absent
#: here has one lifetime, so any write it reports is priced at its short rate.
_CACHE_WRITE_EXTENDED_MULTIPLIERS: dict[str, float] = {
    "anthropic": PROMPT_CACHE_EXTENDED_WRITE_MULTIPLIER,
}


# ============================================================================
# PROMETHEUS METRICS
# ============================================================================
# Track fallback scenarios for monitoring and alerting

pricing_cache_fallback_total = Counter(
    "pricing_cache_fallback_total",
    "Total pricing cache fallbacks (cost returned as 0.0)",
    ["reason"],  # "cache_not_initialized", "model_not_found"
)

if TYPE_CHECKING:
    import redis.asyncio as aioredis

    from src.domains.llm.models import LLMModelPricing

logger = structlog.get_logger(__name__)


# ============================================================================
# DATA STRUCTURES
# ============================================================================


@dataclass
class CachedModelPrice:
    """
    Cached pricing for a single LLM model in USD.

    The semantic of the unit prices is given by ``pricing_unit``:
    - ``per_1m_tokens``: price per 1 million tokens (LLM chat/text). Default.
    - ``per_audio_minute`` / ``per_audio_hour``: price per audio duration
      (STT/TTS).

    ``time_slots`` optionally carries a UTC windowed tariff (ADR-223, shape
    of ``pricing_time_slots.slots_to_jsonb``); ``None`` = flat pricing. The
    default keeps blobs written by a pre-slot release deserializable during
    a rolling deploy.

    Stored in Redis as JSON for fast retrieval in callbacks.
    """

    input_unit_price: float
    output_unit_price: float
    cached_input_unit_price: float  # Input rate when no separate cache rate is declared
    pricing_unit: str = _PER_1M_TOKENS
    time_slots: list[dict[str, Any]] | None = None
    #: The audio pair of a speech-to-speech model (ADR-300), None when the
    #: tariff declares none. Defaults keep a pre-audio blob deserializable.
    audio_input_unit_price: float | None = None
    audio_output_unit_price: float | None = None
    #: What a live model that sees bills a camera's images at (ADR-299
    #: amendment 2026-12-04), None when the tariff declares none. The default
    #: keeps a blob an older worker wrote deserializable.
    video_input_unit_price: float | None = None
    #: What a token written to the prompt cache costs, as a multiple of the
    #: input price: the provider's rule, set when the index is built (ADR-306).
    #: 1.0 = no surcharge, which also keeps a pre-surcharge blob deserializable.
    cache_write_multiplier: float = 1.0
    #: The same for a write at the provider's extended lifetime (ADR-362).
    #: None = the provider has one lifetime -- and the value an older worker's
    #: blob deserializes to, so an extended write is never priced BELOW the
    #: short rate during a rolling deploy.
    cache_write_extended_multiplier: float | None = None

    def to_json(self) -> str:
        """Serialize to JSON for Redis storage."""
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, data: str) -> CachedModelPrice:
        """Deserialize from Redis JSON."""
        parsed = json.loads(data)
        return cls(**parsed)


@dataclass
class PricingCacheData:
    """
    Complete pricing cache data stored in Redis.

    Single Redis key contains all model prices + exchange rate for atomic updates.
    """

    models: dict[str, CachedModelPrice]
    usd_eur_rate: float
    last_refresh_ts: float  # Unix timestamp

    def to_json(self) -> str:
        """Serialize to JSON for Redis storage."""
        return json.dumps(
            {
                "models": {k: asdict(v) for k, v in self.models.items()},
                "usd_eur_rate": self.usd_eur_rate,
                "last_refresh_ts": self.last_refresh_ts,
            }
        )

    @classmethod
    def from_json(cls, data: str | bytes) -> PricingCacheData:
        """Deserialize from Redis JSON.

        redis-py 8 types GET as ``bytes | str`` (decode_responses is not
        narrowed statically); json.loads accepts both natively.
        """
        parsed = json.loads(data)
        models = {k: CachedModelPrice(**v) for k, v in parsed["models"].items()}
        return cls(
            models=models,
            usd_eur_rate=parsed["usd_eur_rate"],
            last_refresh_ts=parsed["last_refresh_ts"],
        )


# ============================================================================
# CACHE SERVICE
# ============================================================================

# Module-level cache for sync access (populated from Redis)
_local_cache: PricingCacheData | None = None


def capture_pricing_snapshot() -> PricingCacheData:
    """Retain one published tariff/FX generation before provider execution.

    Refreshes replace the complete cache object; published generations are
    never mutated. Keeping this reference also preserves prices for a model
    alias the provider only reports when its response arrives.
    """
    return _local_cache or PricingCacheData({}, settings.default_usd_eur_rate, 0)


def build_price_index(rows: Iterable[LLMModelPricing]) -> dict[str, CachedModelPrice]:
    """Index active pricing rows by their model's exact name.

    The caller must supply the rows ordered by ``(effective_from DESC, id DESC)``
    with the ``model`` relationship loaded: **the first row seen for a model
    wins**. That rule matters on databases predating the partial unique index,
    where several rows could carry ``is_active`` for the same model and the
    surviving one was whichever PostgreSQL happened to return last.

    Indexing uses the exact catalogue name, never the normalised one — the
    normalisation fallback belongs to the read side
    (:func:`~src.core.llm_utils.resolve_priced_name`), so a model that owns an
    explicit tariff keeps it.

    Args:
        rows: Active ``LLMModelPricing`` rows, ordered most recent first.

    Returns:
        Mapping of exact model name to its cached price.
    """
    index: dict[str, CachedModelPrice] = {}
    for pricing in rows:
        provider = str(getattr(pricing.model.provider, "value", pricing.model.provider))
        index.setdefault(
            pricing.model.model_name,
            CachedModelPrice(
                input_unit_price=float(pricing.input_unit_price),
                output_unit_price=float(pricing.output_unit_price),
                cached_input_unit_price=(
                    float(pricing.input_unit_price)
                    if pricing.cached_input_unit_price is None
                    else float(pricing.cached_input_unit_price)
                ),
                pricing_unit=pricing.pricing_unit.value,
                time_slots=pricing.time_slots or None,
                audio_input_unit_price=(
                    None
                    if pricing.audio_input_unit_price is None
                    else float(pricing.audio_input_unit_price)
                ),
                audio_output_unit_price=(
                    None
                    if pricing.audio_output_unit_price is None
                    else float(pricing.audio_output_unit_price)
                ),
                video_input_unit_price=(
                    None
                    if pricing.video_input_unit_price is None
                    else float(pricing.video_input_unit_price)
                ),
                cache_write_multiplier=_CACHE_WRITE_MULTIPLIERS.get(provider, 1.0),
                cache_write_extended_multiplier=_CACHE_WRITE_EXTENDED_MULTIPLIERS.get(provider),
            ),
        )
    return index


def get_cached_model_price(model: str) -> CachedModelPrice | None:
    """The cached tariff of a model, exact name first then normalised (sync-safe).

    The read side of ``resolve_priced_name`` for a caller that needs the
    RATES rather than a cost — the live meter publishes them to the browser,
    which counts on the person's own key (ADR-300 wave 3).

    Args:
        model: The model name as the provider or the caller reports it.

    Returns:
        The cached price, or None when the cache is cold or the model unpriced.
    """
    if _local_cache is None:
        return None
    priced_name = resolve_priced_name(model, _local_cache.models.__contains__)
    return _local_cache.models.get(priced_name) if priced_name else None


class PricingCacheService:
    """
    Service for managing LLM pricing cache in Redis.

    Provides async methods for cache refresh and sync methods for cost estimation.
    Uses AsyncPricingService as the source of truth for pricing data.
    """

    def __init__(self, redis_client: aioredis.Redis) -> None:
        """
        Initialize pricing cache service.

        Args:
            redis_client: Redis client from get_redis_cache()
        """
        self.redis = redis_client
        self._cache_key = REDIS_KEY_PRICING_CACHE

    async def refresh_from_database(self) -> bool:
        """
        Refresh pricing cache from database using AsyncPricingService.

        Loads all active model prices and current USD/EUR rate,
        then stores them in Redis for sync access.

        Returns:
            True if refresh succeeded, False otherwise
        """
        global _local_cache
        import time

        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        from src.domains.llm.models import LLMModelPricing
        from src.domains.llm.pricing_service import AsyncPricingService
        from src.infrastructure.database import get_db_context

        try:
            async with get_db_context() as session:
                # Load all active model prices, eagerly fetching the model row
                # so pricing.model.model_name does not trigger a lazy-load
                # (LLMModelPricing.model uses lazy="raise").
                stmt = (
                    select(LLMModelPricing)
                    .options(selectinload(LLMModelPricing.model))
                    .where(LLMModelPricing.is_active)
                    # Deterministic order: the first row seen for a model is its
                    # most recent active tariff. The partial unique index added by
                    # migration 6e7f8a9b0c1d makes duplicates impossible, but the
                    # ordering keeps this read honest against a database that
                    # predates it (a rolling deploy reaches this code first).
                    .order_by(
                        LLMModelPricing.effective_from.desc(),
                        LLMModelPricing.id.desc(),
                    )
                )
                result = await session.scalars(stmt)

                models = build_price_index(result.all())

                # Load USD/EUR rate using existing service
                # Fallback to settings.default_usd_eur_rate (from .env or constants.py)
                usd_eur_rate = settings.default_usd_eur_rate
                try:
                    pricing_service = AsyncPricingService(
                        session,
                        cache_ttl_seconds=settings.llm_pricing_cache_ttl_seconds,
                    )
                    rate = await pricing_service.get_active_currency_rate(
                        _CURRENCY_USD, _CURRENCY_EUR
                    )
                    usd_eur_rate = float(rate)
                except ValueError:
                    logger.warning(
                        "pricing_cache_currency_rate_unavailable",
                        fallback_rate=settings.default_usd_eur_rate,
                    )

            # Create cache data
            cache_data = PricingCacheData(
                models=models,
                usd_eur_rate=usd_eur_rate,
                last_refresh_ts=time.time(),
            )

            # Store in Redis with TTL from settings
            ttl_seconds = settings.llm_pricing_cache_ttl_seconds
            await self.redis.set(
                self._cache_key,
                cache_data.to_json(),
                ex=ttl_seconds,
            )

            # Update local cache for sync access
            _local_cache = cache_data

            logger.info(
                "pricing_cache_refreshed",
                models_count=len(models),
                usd_eur_rate=usd_eur_rate,
                ttl_seconds=ttl_seconds,
            )
            return True

        except Exception as e:
            logger.error(
                "pricing_cache_refresh_failed",
                error=str(e),
                error_type=type(e).__name__,
            )
            return False

    async def load_from_redis(self) -> bool:
        """
        Load pricing cache from Redis into local memory.

        Called by the cross-worker invalidation, where a peer has just
        published the blob (``load_published_pricing_cache``), and at startup
        only when the database cannot answer (``refresh_pricing_cache``) —
        startup otherwise rebuilds from the database. Returns False
        (forcing a rebuild from DB) if the serialised payload is incompatible
        — e.g. after a column rename when the previous deploy left an old
        format in Redis.

        Returns:
            True if cache was loaded, False if not found or schema mismatch
        """
        global _local_cache

        try:
            data = await self.redis.get(self._cache_key)
            if data:
                _local_cache = PricingCacheData.from_json(data)
                logger.info(
                    "pricing_cache_loaded_from_redis",
                    models_count=len(_local_cache.models),
                )
                return True
            return False
        except (KeyError, TypeError, ValueError) as e:
            # Redis blob is in an old/incompatible shape (e.g. produced by
            # a previous deploy before the column rename). Drop it; the
            # caller will refresh from DB.
            logger.warning(
                "pricing_cache_redis_blob_incompatible_dropping",
                error=str(e),
                error_type=type(e).__name__,
            )
            with suppress(Exception):
                await self.redis.delete(self._cache_key)
            return False
        except Exception as e:
            logger.warning(
                "pricing_cache_load_failed",
                error=str(e),
            )
            return False

    async def invalidate_and_refresh(self) -> bool:
        """Refresh pricing cache and notify all workers.

        What every writer of a tariff calls — the admin routes after a pricing
        mutation, the workbook import, the manual reload. Each worker keeps its
        prices in memory, so a refresh that is not published leaves the other
        workers billing the old tariff until they restart (ADR-063). Nothing is
        published after a failed refresh: the others would adopt a blob that
        says nothing new.

        Returns:
            True if refresh succeeded, False otherwise.
        """
        from src.core.constants import CACHE_NAME_PRICING
        from src.infrastructure.cache.invalidation import publish_cache_invalidation

        success = await self.refresh_from_database()
        if success:
            await publish_cache_invalidation(CACHE_NAME_PRICING)
        return success


# ============================================================================
# MODULE-LEVEL FUNCTIONS (for use in callbacks)
# ============================================================================


def get_cached_cost_usd_eur(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int = 0,
    at: datetime | None = None,
    *,
    cache_write_tokens: int = 0,
    cache_write_extended_tokens: int = 0,
    snapshot: PricingCacheData | None = None,
) -> tuple[float, float]:
    """
    Estimate cost in both USD and EUR using cached prices (sync-safe for callbacks).

    Synchronous: it reads the worker's in-memory cache (rebuilt from the
    database, see the module docstring), with no database access and no await.

    Mirrors AsyncPricingService.calculate_token_cost() return signature for consistency.

    Token-based costing only applies to ``pricing_unit='per_1m_tokens'`` models.
    Audio-billed models (STT/TTS) must go through
    :func:`get_cached_cost_audio_usd_eur` instead.

    Args:
        model: LLM model name (e.g., "gpt-4.1-mini", "o1-mini")
        prompt_tokens: Number of prompt/input tokens
        completion_tokens: Number of completion/output tokens
        cached_tokens: Number of cached input tokens (default: 0)
        at: Billing instant used for time-slot tariff resolution (ADR-223).
            Defaults to now (UTC) — the call instant, which is also the
            instant persisted with the usage log.
        cache_write_tokens: The part of ``prompt_tokens`` written to the
            provider's prompt cache (``UsageTokens.cache_write``). Already priced
            at the input rate inside ``prompt_tokens``, it adds the tariff's write
            surcharge (``cache_write_multiplier`` - 1) — ADR-306. A caller whose
            usage carries writes must pass them: the guard
            ``test_cache_write_reaches_every_price`` holds every call site.
        cache_write_extended_tokens: The part of ``cache_write_tokens`` written
            at the provider's extended lifetime (``UsageTokens
            .cache_write_extended``), which pays the extended rate instead —
            ADR-362. Only the turn's doors can meet one (the same guard).

    Returns:
        Tuple of (cost_usd, cost_eur) as floats
        Returns (0.0, 0.0) if cache not initialized, model not found, or
        the model uses a non-token pricing unit.
    """
    cache = snapshot if snapshot is not None else _local_cache
    if cache is None:
        logger.debug("pricing_cache_not_initialized", model=model)
        pricing_cache_fallback_total.labels(reason="cache_not_initialized").inc()
        return (0.0, 0.0)

    priced_name = resolve_priced_name(model, cache.models.__contains__)
    prices = cache.models.get(priced_name) if priced_name else None

    if not prices:
        # Name the fallback that was attempted: an operator investigating a
        # zero-cost model needs to know which keys were looked up, not just
        # that the lookup failed.
        logger.debug(
            "pricing_cache_model_not_found",
            model=model,
            normalized_candidate=normalize_model_name(model),
            available_models=len(cache.models),
        )
        pricing_cache_fallback_total.labels(reason="model_not_found").inc()
        return (0.0, 0.0)

    if prices.pricing_unit != _PER_1M_TOKENS:
        logger.warning(
            "token_cost_called_for_non_token_pricing_unit",
            model=model,
            pricing_unit=prices.pricing_unit,
        )
        return (0.0, 0.0)

    total_usd = _tariff_cost_usd(
        prices,
        prompt_tokens,
        completion_tokens,
        cached_tokens,
        at,
        cache_write_tokens=cache_write_tokens,
        cache_write_extended_tokens=cache_write_extended_tokens,
    )
    return (total_usd, total_usd * cache.usd_eur_rate)


def quote_cached_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int = 0,
    at: datetime | None = None,
    *,
    cache_write_tokens: int = 0,
    cache_write_extended_tokens: int = 0,
) -> float | None:
    """What token counts cost at the cached tariff, in USD, counting nothing.

    The quiet sibling of :func:`get_cached_cost_usd_eur` (same tariff, same
    arithmetic) for a reader that PRICES AGAIN what was already priced.
    ``pricing_cache_fallback_total`` counts a miss at every door that prices
    a call as it is made — the ledger's, the metrics callback's, the
    proactive and journal accountings; one unpriced call counts at two or
    three of them. The conversation metric reads the thread's window again
    at every turn, so a miss counted there would count every unpriced answer
    of the window again at every turn.

    Args:
        model: LLM model name as the response names it.
        prompt_tokens: Prompt tokens, cache reads excluded.
        completion_tokens: Completion tokens.
        cached_tokens: Prompt tokens read from the provider's cache.
        at: Billing instant for a time-slot tariff (ADR-223); now when None.
        cache_write_tokens: The part of ``prompt_tokens`` written to the prompt
            cache (see :func:`get_cached_cost_usd_eur`).
        cache_write_extended_tokens: The part of ``cache_write_tokens`` written
            at the extended lifetime (see :func:`get_cached_cost_usd_eur`).

    Returns:
        The cost in USD, or None when the cache is cold, the model has no
        tariff, or its tariff is not priced per token.
    """
    prices = get_cached_model_price(model)
    if prices is None or prices.pricing_unit != _PER_1M_TOKENS:
        return None
    return _tariff_cost_usd(
        prices,
        prompt_tokens,
        completion_tokens,
        cached_tokens,
        at,
        cache_write_tokens=cache_write_tokens,
        cache_write_extended_tokens=cache_write_extended_tokens,
    )


def _tariff_cost_usd(
    prices: CachedModelPrice,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int,
    at: datetime | None,
    *,
    cache_write_tokens: int,
    cache_write_extended_tokens: int,
) -> float:
    """What token counts cost under one per-token tariff, in USD.

    The one arithmetic of both token doors: a slot active at ``at`` (now when
    None) overrides the three unit prices (ADR-223), and a written token pays
    the tariff's surcharge over the input price it already paid (ADR-306) — at
    the extended rate for the part written at the extended lifetime (ADR-362).

    Args:
        prices: A tariff priced per 1M tokens.
        prompt_tokens: Prompt tokens, cache reads excluded.
        completion_tokens: Completion tokens.
        cached_tokens: Prompt tokens read from the provider's cache.
        at: Billing instant; now (UTC) when None.
        cache_write_tokens: The part of ``prompt_tokens`` written to the cache.
        cache_write_extended_tokens: The part of ``cache_write_tokens`` written
            at the extended lifetime; bounded by ``cache_write_tokens``.

    Returns:
        The cost in USD.
    """
    # Time-slot tariff (ADR-223): a slot active at the billing instant
    # overrides all three unit prices; otherwise the flat base applies.
    slot = find_active_slot(prices.time_slots, at or datetime.now(UTC))
    if slot is not None:
        input_price = float(slot["input_unit_price"])
        output_price = float(slot["output_unit_price"])
        raw_cached = slot.get("cached_input_unit_price")
        cached_price = input_price if raw_cached is None else float(raw_cached)
    else:
        input_price = prices.input_unit_price
        output_price = prices.output_unit_price
        cached_price = prices.cached_input_unit_price

    # Calculate cost (USD per 1M tokens)
    input_cost = (prompt_tokens / 1_000_000) * input_price
    output_cost = (completion_tokens / 1_000_000) * output_price
    cached_cost = (cached_tokens / 1_000_000) * cached_price
    extended = max(0, min(cache_write_extended_tokens, cache_write_tokens))
    extended_multiplier = (
        prices.cache_write_multiplier
        if prices.cache_write_extended_multiplier is None
        else prices.cache_write_extended_multiplier
    )
    write_surcharge = (input_price / 1_000_000) * (
        (cache_write_tokens - extended) * (prices.cache_write_multiplier - 1)
        + extended * (extended_multiplier - 1)
    )
    return input_cost + output_cost + cached_cost + write_surcharge


def get_cached_cost_audio_usd_eur(
    model: str,
    duration_seconds: float,
) -> tuple[float, float]:
    """
    Estimate audio-billed cost (STT/TTS) in both USD and EUR (sync-safe).

    Mirror of :func:`get_cached_cost_usd_eur` for models priced by audio
    duration rather than tokens. Selects the multiplier based on
    ``pricing_unit``:

    - ``per_audio_hour`` (e.g. ElevenLabs Scribe at $0.22/hour):
      ``cost_usd = duration_seconds / 3600 * input_unit_price``
    - ``per_audio_minute``:
      ``cost_usd = duration_seconds / 60 * input_unit_price``

    Args:
        model: STT/TTS model name (e.g., "scribe_v2")
        duration_seconds: Duration of the audio segment in seconds

    Returns:
        Tuple of (cost_usd, cost_eur) as floats. Returns (0.0, 0.0) if cache
        not initialized, model not found, or the model is token-priced
        (caller should use ``get_cached_cost_usd_eur`` instead).
    """
    if _local_cache is None:
        logger.debug("pricing_cache_not_initialized", model=model)
        pricing_cache_fallback_total.labels(reason="cache_not_initialized").inc()
        return (0.0, 0.0)

    if duration_seconds <= 0:
        return (0.0, 0.0)

    priced_name = resolve_priced_name(model, _local_cache.models.__contains__)
    prices = _local_cache.models.get(priced_name) if priced_name else None

    if not prices:
        logger.debug(
            "pricing_cache_audio_model_not_found",
            model=model,
            normalized_candidate=normalize_model_name(model),
            available_models=len(_local_cache.models),
        )
        pricing_cache_fallback_total.labels(reason="model_not_found").inc()
        return (0.0, 0.0)

    if prices.pricing_unit == "per_audio_hour":
        cost_usd = (duration_seconds / 3600.0) * prices.input_unit_price
    elif prices.pricing_unit == "per_audio_minute":
        cost_usd = (duration_seconds / 60.0) * prices.input_unit_price
    else:
        logger.warning(
            "audio_cost_called_for_non_audio_pricing_unit",
            model=model,
            pricing_unit=prices.pricing_unit,
        )
        return (0.0, 0.0)

    cost_eur = cost_usd * _local_cache.usd_eur_rate
    return (cost_usd, cost_eur)


def get_cached_cost(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int = 0,
    at: datetime | None = None,
    *,
    cache_write_tokens: int = 0,
    cache_write_extended_tokens: int = 0,
    snapshot: PricingCacheData | None = None,
) -> float:
    """
    Estimate cost using cached prices (sync-safe for callbacks).

    Synchronous: it reads the worker's in-memory cache (rebuilt from the
    database, see the module docstring), with no database access and no await.

    Args:
        model: LLM model name (e.g., "gpt-4.1-mini", "o1-mini")
        prompt_tokens: Number of prompt/input tokens
        completion_tokens: Number of completion/output tokens
        cached_tokens: Number of cached input tokens (default: 0)
        at: Call-start instant for UTC time-slot resolution; defaults to now.
        cache_write_tokens: The part of ``prompt_tokens`` written to the prompt
            cache (see :func:`get_cached_cost_usd_eur`).
        cache_write_extended_tokens: The part of ``cache_write_tokens`` written
            at the extended lifetime (see :func:`get_cached_cost_usd_eur`).

    Returns:
        Estimated cost in configured currency (EUR if settings.default_currency == "EUR")
        Returns 0.0 if model not found in cache
    """
    cost_usd, cost_eur = get_cached_cost_usd_eur(
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_tokens=cached_tokens,
        at=at,
        cache_write_tokens=cache_write_tokens,
        cache_write_extended_tokens=cache_write_extended_tokens,
        snapshot=snapshot,
    )

    # Return cost in configured currency
    if settings.default_currency.upper() == _CURRENCY_EUR:
        return cost_eur

    return cost_usd


def is_cache_initialized() -> bool:
    """Check if pricing cache is initialized and available."""
    return _local_cache is not None


def get_cached_usd_eur_rate(snapshot: PricingCacheData | None = None) -> float:
    """
    Get USD/EUR exchange rate from cache (sync-safe).

    Returns the cached exchange rate, or falls back to settings.default_usd_eur_rate
    if cache is not initialized.

    Returns:
        USD to EUR exchange rate (e.g., 0.93 means 1 USD = 0.93 EUR)
    """
    cache = snapshot if snapshot is not None else _local_cache
    if cache is None:
        return settings.default_usd_eur_rate

    return cache.usd_eur_rate


def get_cache_stats() -> dict:
    """Get pricing cache statistics for monitoring."""
    if _local_cache is None:
        return {"initialized": False, "models_count": 0}

    return {
        "initialized": True,
        "models_count": len(_local_cache.models),
        "usd_eur_rate": _local_cache.usd_eur_rate,
        "last_refresh_ts": _local_cache.last_refresh_ts,
    }


# ============================================================================
# INITIALIZATION HELPER
# ============================================================================


async def refresh_pricing_cache() -> bool:
    """Rebuild the pricing cache from the DATABASE, and republish the blob.

    What a worker runs at startup, and it never starts from the Redis blob: a
    worker keeps its in-memory prices for its whole life, and a blob written
    before a deploy's pricing migration still carries the old tariffs —
    measured on Docker dev 2026-09-23, the API restarted after the DeepSeek
    weekday migration and kept billing Saturday peak hours at double from a
    47-minute-old blob. The read is one query over the active tariffs.

    When the database cannot answer at boot, the published blob is adopted
    after all: an older tariff prices calls better than no cache, which bills
    every call at zero for the worker's whole life.

    Returns:
        True if the cache was rebuilt or, failing that, adopted from the blob
    """
    try:
        from src.infrastructure.cache.redis import get_redis_cache

        redis = await get_redis_cache()
        service = PricingCacheService(redis)
        if await service.refresh_from_database():
            return True
        logger.warning("pricing_cache_startup_adopting_published_blob")
        return await service.load_from_redis()

    except Exception as e:
        logger.error(
            "pricing_cache_initialization_failed",
            error=str(e),
            error_type=type(e).__name__,
        )
        return False


async def refresh_and_publish_pricing_cache() -> bool:
    """Rebuild from the database, then tell every worker to adopt the result.

    What every writer of a table this cache holds calls, AFTER its commit: the
    tariff routes, the workbook import, the explicit reload, and both writers
    of the USD→EUR rate — the admin route and the daily sync — because that
    rate converts every cached cost to euros. The rebuild reads through a
    session of its own, so before the commit it would read, and publish, the
    state being replaced.

    Returns:
        True when the cache was rebuilt and the invalidation published
    """
    from src.infrastructure.cache.redis import get_redis_cache

    redis = await get_redis_cache()
    return await PricingCacheService(redis).invalidate_and_refresh()


async def load_published_pricing_cache() -> bool:
    """Adopt the blob a peer worker just published, or rebuild when it is gone.

    What the cross-worker invalidation runs (ADR-063): the worker that wrote a
    tariff rebuilt from the database and published the blob BEFORE notifying,
    so the blob is the fresh one and N workers need not re-read the table.

    Returns:
        True if the cache was loaded or rebuilt, False otherwise
    """
    try:
        from src.infrastructure.cache.redis import get_redis_cache

        redis = await get_redis_cache()
        service = PricingCacheService(redis)
        if await service.load_from_redis():
            return True
        return await service.refresh_from_database()

    except Exception as e:
        logger.error(
            "pricing_cache_reload_failed",
            error=str(e),
            error_type=type(e).__name__,
        )
        return False
