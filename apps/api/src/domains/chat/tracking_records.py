"""The in-memory shapes a :class:`TrackingContext` aggregates before persistence.

One record per billable event -- an LLM call, an image generation, a Google API
call, a TTS synthesis -- accumulated in memory during a run and flushed to the
database once, at the end. They live apart from the service because they are a
data contract: ``run_records`` and the debug panel read them, and the service
that fills them has no business owning their shape.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, NamedTuple

from src.core.field_names import FIELD_COST_EUR, FIELD_MODEL_NAME, FIELD_NODE_NAME
from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur, get_cached_usd_eur_rate


class TokenUsageRecord(NamedTuple):
    """
    In-memory record of token usage for a single LLM node call.

    Used by TrackingContext to aggregate tokens before DB persistence.
    """

    node_name: str
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    cached_tokens: int
    cost_usd: float
    cost_eur: float
    usd_to_eur_rate: Decimal
    # Duration tracking for debug panel (v3.2)
    duration_ms: float = 0.0
    # Call type for debug panel pipeline reconciliation (v3.3)
    call_type: str = "chat"  # "chat" | "embedding" | "decision" | "image_generation"
    # Monotonic sequence counter for chronological ordering (v3.3)
    sequence: int = 0
    # Start position on the RUN timeline in ms (v3.4 debug-panel waterfall).
    # Anchored on the run-level t0 shared by every TrackingContext of the
    # run — the per-context `sequence` cannot order calls across contexts.
    started_offset_ms: float = 0.0
    # Observation fields (ADR-244) — persisted to token_usage_logs so a policy
    # can judge a model on objective facts rather than on inferred quality.
    llm_type: str | None = None
    status: str | None = None
    failure_kind: str | None = None
    # The parameters actually SENT (ADR-263 lot 7). Normalised to one
    # vocabulary — three providers spell the output cap three ways — and read
    # from what LangChain hands the callback, which is the only one of LIA's
    # three answers that survives a later configuration change.
    provider: str | None = None
    temperature: float | None = None
    top_p: float | None = None
    max_output_tokens: int | None = None
    reasoning_level: str | None = None
    reasoning_budget_tokens: int | None = None
    params_digest: str | None = None
    # The model the request NAMED — the slot's configuration (B8). ``model_name``
    # is what the provider REPORTED, which is what is billed; the two differ
    # when a provider resolves an alias or answers under a dated snapshot.
    # Shown by the debug panel, not a column of token_usage_logs.
    requested_model: str | None = None
    # The UTC billing instant (call start), kept through delayed persistence.
    created_at: datetime | None = None
    # The prompt-cache writes inside ``prompt_tokens`` (ADR-306) and the part of
    # them written for the extended lifetime (ADR-362): persisted, so a cost
    # rebuilt from the row's counts and its tariff is the cost that was billed.
    cache_write_tokens: int = 0
    cache_write_extended_tokens: int = 0


def token_log_row(record: TokenUsageRecord) -> dict[str, Any]:
    """One model call, as a ``token_usage_logs`` row (``bulk_create_token_logs``).

    Beside the record for the reason ``breakdown_entry`` is: describing a record
    is the record's own subject, and the tracking context is at its size ceiling.

    Args:
        record: The call's in-memory record.

    Returns:
        The row's values, keyed as the repository reads them.
    """
    return {
        FIELD_NODE_NAME: record.node_name,
        FIELD_MODEL_NAME: record.model_name,
        "prompt_tokens": record.prompt_tokens,
        "completion_tokens": record.completion_tokens,
        "cached_tokens": record.cached_tokens,
        "cache_write_tokens": record.cache_write_tokens,
        "cache_write_extended_tokens": record.cache_write_extended_tokens,
        "cost_usd": record.cost_usd,
        FIELD_COST_EUR: record.cost_eur,
        "usd_to_eur_rate": record.usd_to_eur_rate,
        "created_at": record.created_at,
        # Observation columns (ADR-244). ``duration_ms`` was already measured
        # for the debug panel; persisting it costs nothing.
        "latency_ms": round(record.duration_ms) if record.duration_ms else None,
        "llm_type": record.llm_type,
        "status": record.status,
        "failure_kind": record.failure_kind,
        # ADR-263 lot 7: what was SENT, not what is configured.
        "provider": record.provider,
        "temperature": record.temperature,
        "top_p": record.top_p,
        "max_output_tokens": record.max_output_tokens,
        "reasoning_level": record.reasoning_level,
        "reasoning_budget_tokens": record.reasoning_budget_tokens,
        "params_digest": record.params_digest,
    }


class ImageGenerationRecord(NamedTuple):
    """
    In-memory record of an image generation call (immutable).

    Used by TrackingContext to aggregate image generation costs before DB persistence.
    Mirrors GoogleApiRecord pattern for consistency.

    Attributes:
        model: Image generation model used (e.g., "gpt-image-1").
        quality: Quality level used (e.g., "medium").
        size: Image dimensions used (e.g., "1024x1024").
        image_count: Number of images generated.
        cost_usd: Total cost in USD for this call.
        cost_eur: Total cost in EUR for this call.
        usd_to_eur_rate: Exchange rate used.
        prompt_preview: First 200 characters of the prompt (for audit).
        input_image_count: Reference images sent to an edit; their per-image
            price is part of ``cost_usd`` when the family bills them (ADR-305).
    """

    model: str
    quality: str
    size: str
    image_count: int
    cost_usd: Decimal
    cost_eur: Decimal
    usd_to_eur_rate: Decimal
    prompt_preview: str
    duration_ms: float = 0.0
    # Start position on the run timeline in ms (debug-panel waterfall).
    started_offset_ms: float = 0.0
    input_image_count: int = 0


class GoogleApiRecord(NamedTuple):
    """
    In-memory record of a Google API call (immutable).

    Used by TrackingContext to aggregate Google API usage before DB persistence.
    Mirrors TokenUsageRecord pattern for consistency.
    """

    api_name: str
    endpoint: str
    cost_usd: Decimal
    cost_eur: Decimal
    usd_to_eur_rate: Decimal
    cached: bool = False
    #: Billable events the call is: 1 for a request, the element count for a
    #: Route Matrix (Google bills it per element returned).
    units: int = 1


class TTSUsageRecord(NamedTuple):
    """
    In-memory record of a TTS synthesis call (immutable).

    Mirrors STT cost attribution but on the assistant bubble: each call adds
    one row to the in-memory list and the aggregate is later persisted on
    ``conversation_messages.tts_*`` columns by ``archive_message``. A free
    engine (Edge) is never recorded (:func:`src.domains.voice.spoken.speak`) —
    its row stays NULL.
    """

    provider: str
    model: str
    characters: int
    cost_usd: Decimal
    cost_eur: Decimal
    usd_to_eur_rate: Decimal
    duration_ms: float = 0.0


def tts_usage_record(
    provider: str,
    model: str,
    characters: int,
    duration_ms: float = 0.0,
    *,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    billed_units: int | None = None,
) -> TTSUsageRecord:
    """Price one synthesis on the units its vendor bills.

    A text-billed engine is priced on what it was sent — characters, or UTF-8
    bytes for an engine billed per byte (``billed_units``): the catalogue's TTS
    rows carry that unit on the input axis (ADR-081, ADR-345). A token-billed
    engine is priced on the tokens its usage report states — text in on the
    input axis, audio out on the output axis — never on characters, which
    under-bill such an engine by about a hundred times (measured 2026-09-26:
    510 characters, 125 tokens in, 949 audio tokens out).

    Args:
        provider: TTS provider id.
        model: TTS model (the pricing row's name).
        characters: Characters synthesised (always recorded, for display).
        duration_ms: Synthesis duration (debug panel hint).
        input_tokens: Text tokens the vendor counted, for a token-billed engine.
        output_tokens: Audio tokens the vendor produced, for a token-billed engine.
        billed_units: The text units a text-billed engine charges, when they
            are not the characters (``None``: the characters are).

    Returns:
        The priced record.
    """
    token_billed = input_tokens is not None and output_tokens is not None
    text_units = billed_units if billed_units is not None else characters
    cost_usd, cost_eur = get_cached_cost_usd_eur(
        model=model,
        prompt_tokens=(input_tokens or 0) if token_billed else text_units,
        completion_tokens=(output_tokens or 0) if token_billed else 0,
        cached_tokens=0,
        cache_write_tokens=0,
    )
    return TTSUsageRecord(
        provider=provider,
        model=model,
        characters=characters,
        cost_usd=Decimal(str(cost_usd)),
        cost_eur=Decimal(str(cost_eur)),
        usd_to_eur_rate=Decimal(str(get_cached_usd_eur_rate())),
        duration_ms=duration_ms,
    )


def breakdown_entry(record: TokenUsageRecord) -> dict[str, Any]:
    """One model call, as the debug panel reads it.

    Beside the record rather than inside the tracking context: describing a
    record is the record's own subject, and the context is at its size ceiling.

    Every key is present on EVERY call, ``None`` where nothing was observed
    (B8): a key present on one row and absent on another makes the panel's rows
    disagree about what a row is, and a DEFAULT printed where nothing was
    measured would name a value the provider never saw.

    Args:
        record: One committed call of the run.

    Returns:
        The entry, carrying what was billed, what was SENT and what came back.
    """
    return {
        "node_name": record.node_name,
        "model_name": record.model_name,
        "requested_model": record.requested_model,
        "tokens_in": record.prompt_tokens,
        "tokens_out": record.completion_tokens,
        "tokens_cache": record.cached_tokens,
        "cost_eur": float(record.cost_eur),
        "duration_ms": record.duration_ms,
        "call_type": record.call_type,
        "sequence": record.sequence,
        "started_offset_ms": record.started_offset_ms,
        # The configured SLOT — the graph node says WHERE it ran, never WHICH
        # configuration.
        "llm_type": record.llm_type,
        "status": record.status,
        "failure_kind": record.failure_kind,
        # The parameters actually SENT (ADR-263 lot 7), read from what LangChain
        # handed the callback.
        "provider": record.provider,
        "temperature": record.temperature,
        "top_p": record.top_p,
        "max_output_tokens": record.max_output_tokens,
        "reasoning_level": record.reasoning_level,
        "reasoning_budget_tokens": record.reasoning_budget_tokens,
        "params_digest": record.params_digest,
    }
