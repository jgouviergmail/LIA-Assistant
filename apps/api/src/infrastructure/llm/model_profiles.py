"""
Model Profiles — LLM Capability Detection (DB-backed).

Provides a unified way to query LLM capabilities (structured output, tool
calling, max tokens, etc.) across providers. Uses LangChain's native
``.profile`` attribute when available, otherwise falls back to the
DB-backed :class:`ModelCapabilitiesCache` (populated at boot from the
``llm_models`` table).

Architecture (after the v1.x DB-source-of-truth release):
- Priority 1: Native ``.profile`` attribute (provider-specific, most accurate)
- Priority 2: ``ModelCapabilitiesCache`` exact match
- Priority 3: ``ModelCapabilitiesCache`` after ``normalize_model_name()``
- Priority 4: ``CONSERVATIVE_DEFAULT`` (safe defaults — emits a warning)

Usage:
    >>> from src.infrastructure.llm.model_profiles import get_model_profile
    >>> profile = get_model_profile(llm, "openai", "gpt-4.1-mini")
    >>> if profile.supports_tool_calling:
    ...     llm = llm.bind_tools(tools)
    >>> if profile.supports_structured_output:
    ...     llm = llm.with_structured_output(schema, strict=profile.supports_strict_mode)
"""

from dataclasses import dataclass, field
from typing import Any, Final

from langchain_core.language_models.chat_models import BaseChatModel

from src.core.constants import CAPABILITY_PROVENANCE_DECLARED
from src.core.llm_utils import normalize_model_name
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class ModelProfile:
    """
    LLM capability profile for a specific model.

    Attributes:
        max_input_tokens: Maximum context window size
        max_output_tokens: Maximum tokens in response
        supports_structured_output: Can use .with_structured_output()
        supports_tool_calling: Can use .bind_tools()
        supports_strict_mode: Can use strict=True in structured output (OpenAI only)
        supports_streaming: Can stream responses
        supports_vision: Can process images
        supports_temperature: Whether the model's API accepts the
            ``temperature`` sampling parameter. Drives Configuration LLM
            admin UI conditional rendering (philosophy A — raw truth).
        supports_top_p: Whether the model's API accepts ``top_p``.
        supports_frequency_penalty: Whether the model's API accepts
            ``frequency_penalty``.
        supports_presence_penalty: Whether the model's API accepts
            ``presence_penalty``.
        cost_per_1m_input: Cost per 1M input tokens (USD)
        cost_per_1m_cached_input: Cost per 1M cached input tokens (USD)
        cost_per_1m_output: Cost per 1M output tokens (USD)
        is_reasoning_model: Special reasoning model (o-series, GPT-5, deepseek-reasoner)
        model_id: Identifier of the model (mirrors ``llm_models.model_name``).
            Required by ``reasoning_validation.validate_reasoning_effort`` to
            surface the model name in HTTP 422 error contexts.
        kind: Model classification (chat / image / audio / realtime / tts /
            embedding) used for UI filtering. Defaults to ``"chat"`` so legacy
            callers / fallback profiles remain valid.
        reasoning_enum_values: The ladder narrowing — the ONE catalogue value
            the reasoning resolution reads. It may only narrow the family's
            ladder (``resolve_reasoning_profile``), never widen it. ``None`` =
            the family's own ladder applies.
        reasoning_doc_i18n_key: Frontend lookup key for the English-only
            documentation string shown next to the widget.
        capability_provenance: Which authority filled the capability fields —
            ``declared`` (column defaults nobody curated), ``imported`` (from
            the vendored registry snapshot) or ``verified`` (a human
            confirmed). ``declared`` must not beat ``MODEL_CONTEXT_WINDOWS``.
        supports_deferred_tools: The vendor defers tool loading for this model
            on the API LIA calls it through (ADR-404); inert where LIA has no
            mechanism for its provider.
        max_tools: The most tools LIA may bind to one request eagerly;
            ``None`` = no known ceiling.
        metadata: Additional provider-specific metadata
    """

    max_input_tokens: int = 8192
    max_output_tokens: int = 4096
    supports_structured_output: bool = True
    supports_tool_calling: bool = True
    supports_strict_mode: bool = False
    supports_streaming: bool = True
    supports_vision: bool = False
    # Sampling parameter acceptance (added 2026-05-06) — sourced from
    # ``llm_models.supports_{temperature,top_p,frequency_penalty,presence_penalty}``.
    supports_temperature: bool = True
    supports_top_p: bool = True
    supports_frequency_penalty: bool = True
    supports_presence_penalty: bool = True
    cost_per_1m_input: float = 0.0
    cost_per_1m_cached_input: float | None = None
    cost_per_1m_output: float = 0.0
    is_reasoning_model: bool = False
    # Reasoning + classification (added in the v1.x DB-source-of-truth release —
    # see docs/superpowers/specs/2026-05-06-llm-reasoning-effort-overhaul-design.md).
    model_id: str = ""
    kind: str = "chat"
    reasoning_enum_values: list[str] | None = None
    reasoning_doc_i18n_key: str | None = None
    #: Which authority filled the capability fields — ``declared`` means the
    #: column defaults nobody curated, and must not beat MODEL_CONTEXT_WINDOWS.
    capability_provenance: str = CAPABILITY_PROVENANCE_DECLARED
    # How many tools the model takes (ADR-404), declared and never imported.
    supports_deferred_tools: bool = False
    max_tools: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


#: The metadata key under which a DISCOVERED profile says its model takes audio
#: in (Ollama's ``audio`` capability, ADR-267 amendment 2026-12-04). Writer and
#: readers share this constant: the discovery writes it, :func:`serves_kind` reads it.
PROFILE_AUDIO_INPUT: Final = "audio_input"


def takes_audio_input(profile: ModelProfile) -> bool:
    """Whether the model's own server says it accepts audio as an input."""
    return bool(profile.metadata.get(PROFILE_AUDIO_INPUT))


def serves_kind(profile: ModelProfile, required_kind: str) -> bool:
    """Whether a model of ``profile`` may fill a slot of ``required_kind``.

    Its own kind — or, for a transcription slot (``audio``), a chat model whose
    server says it takes audio in: Ollama transcribes with the models that
    accept audio, most of them chat models, and their kind stays ``chat``
    because that is what every chat slot reads.

    Args:
        profile: The model's profile.
        required_kind: The slot's ``required_kind``.

    Returns:
        Whether the model is of a kind the slot runs.
    """
    return profile.kind == required_kind or (
        required_kind == "audio" and takes_audio_input(profile)
    )


# NOTE: The legacy ``FALLBACK_PROFILES`` in-code catalogue (~30+ models)
# was removed in the v1.x DB-source-of-truth release. Capabilities now
# live in the ``llm_models`` table and are exposed at runtime via
# ``ModelCapabilitiesCache`` (priority 2 in ``get_model_profile``).
# Pricing lives in ``llm_model_pricing`` and is read separately by
# ``AsyncPricingService``.
#
# The full historical snapshot is preserved for re-deployment in
# ``apps/api/alembic/versions/2026_05_05_0002-llm_models_backfill.py``
# (MODELS_DATA + IMAGE_PROVIDERS).

# =============================================================================
# CONSERVATIVE DEFAULT PROFILE
# =============================================================================
# Used when provider is unknown or model has no specific profile
CONSERVATIVE_DEFAULT = ModelProfile(
    max_input_tokens=8192,
    max_output_tokens=4096,
    supports_structured_output=False,
    supports_tool_calling=True,
    supports_strict_mode=False,
    supports_streaming=True,
    supports_vision=False,
)


def get_model_profile(llm: BaseChatModel | None, provider: str, model: str) -> ModelProfile:
    """
    Get capability profile for an LLM model.

    Priority order (after the v1.x DB-source-of-truth refactor):
    1. Native ``.profile`` attribute from the LLM instance (LangChain 1.1+)
    2. :class:`ModelCapabilitiesCache` lookup by ``model_name``
       (DB-sourced, populated at boot from ``llm_models``)
    3. Same lookup with ``normalize_model_name()`` to strip date suffixes
       (e.g. ``gpt-4.1-mini-2025-04-14`` → ``gpt-4.1-mini``)
    4. :data:`CONSERVATIVE_DEFAULT` (safest defaults — logs a warning)

    ``FALLBACK_PROFILES`` was deleted in the v1.x DB-source-of-truth release.
    The runtime catalogue is now :class:`ModelCapabilitiesCache` (DB-backed).

    Args:
        llm: LangChain BaseChatModel instance (optional, for native detection)
        provider: Provider name (kept for native-profile metadata; ignored by
            the cache lookup since ``model_name`` is globally unique)
        model: Model identifier (e.g., "gpt-4.1-mini", "claude-sonnet-4-5")

    Returns:
        :class:`ModelProfile`: Capability profile for the model.
    """
    # Priority 1: Check native .profile attribute (LangChain 1.1+)
    if llm is not None and getattr(llm, "profile", None) is not None:
        logger.debug(
            "model_profile_from_native",
            provider=provider,
            model=model,
            source="native",
        )
        return _convert_native_profile(llm.profile, provider, model)

    # Priority 2: ModelCapabilitiesCache exact match (hot path, O(1))
    # Imported lazily to avoid an import cycle at module load time
    # (model_capabilities_cache imports ModelProfile from this file).
    from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

    cached = ModelCapabilitiesCache.get(model)
    if cached is not None:
        logger.debug(
            "model_profile_from_cache",
            provider=provider,
            model=model,
            source="cache_exact",
        )
        return cached

    # Priority 3: Same lookup after normalizing the model name (date suffixes).
    # Avoid a second hit when the name is already normalized.
    normalized = normalize_model_name(model)
    if normalized != model:
        cached = ModelCapabilitiesCache.get(normalized)
        if cached is not None:
            logger.debug(
                "model_profile_from_cache",
                provider=provider,
                model=model,
                normalized=normalized,
                source="cache_normalized",
            )
            return cached

    # Priority 4: Conservative default (warning so ops can spot misconfigured models).
    logger.warning(
        "model_profile_using_conservative_default",
        provider=provider,
        model=model,
        msg=f"No profile found for {provider}/{model}, using conservative defaults",
    )
    return CONSERVATIVE_DEFAULT


def _convert_native_profile(native_profile: Any, provider: str, model: str) -> ModelProfile:
    """
    Convert LangChain native profile to our ModelProfile format.

    LangChain's profile may have different attribute names or structure.
    This function normalizes it to our standard format.

    Args:
        native_profile: Native profile object from LLM
        provider: Provider name
        model: Model name

    Returns:
        ModelProfile: Standardized profile
    """

    # LangChain 1.x ships ``.profile`` as a plain dict (packaged data); older
    # experiments exposed attribute objects. Read both — the getattr-only
    # version silently degraded every real dict profile to the 8192/4096
    # defaults (bug fixed 2026-08-16, pinned by
    # test_native_dict_profile_is_read_correctly).
    def read(obj: Any, *names: str, default: Any) -> Any:
        for name in names:
            if isinstance(obj, dict):
                if name in obj and obj[name] is not None:
                    return obj[name]
            elif getattr(obj, name, None) is not None:
                return getattr(obj, name)
        return default

    # First name is the langchain 1.x dict key; later names are legacy aliases.
    return ModelProfile(
        max_input_tokens=read(native_profile, "max_input_tokens", "context_window", default=8192),
        max_output_tokens=read(native_profile, "max_output_tokens", "max_tokens", default=4096),
        supports_structured_output=read(
            native_profile, "structured_output", "supports_structured_output", default=True
        ),
        supports_tool_calling=read(
            native_profile, "tool_calling", "supports_tool_calling", "supports_tools", default=True
        ),
        supports_strict_mode=read(native_profile, "supports_strict_mode", default=False)
        and provider == "openai",  # Only OpenAI supports strict mode
        supports_streaming=read(native_profile, "supports_streaming", default=True),
        supports_vision=read(
            native_profile, "image_inputs", "supports_vision", "supports_image_input", default=False
        ),
        # Cost info may not be in native profile
        cost_per_1m_input=read(native_profile, "cost_per_1m_input", default=0.0),
        cost_per_1m_output=read(native_profile, "cost_per_1m_output", default=0.0),
        is_reasoning_model=read(
            native_profile, "reasoning_output", "is_reasoning_model", default=False
        ),
        metadata={"source": "native", "provider": provider, "model": model},
    )


def supports_structured_output(provider: str, model: str | None = None) -> bool:
    """
    Quick check if a provider/model supports structured output.

    Convenience function for simple capability checks without full profile.

    Args:
        provider: Provider name
        model: Optional model name (uses provider default if not specified)

    Returns:
        bool: True if structured output is supported
    """
    profile = get_model_profile(None, provider, model or "default")
    return profile.supports_structured_output


def supports_tool_calling(provider: str, model: str | None = None) -> bool:
    """
    Quick check if a provider/model supports tool calling.

    Convenience function for simple capability checks without full profile.

    Args:
        provider: Provider name
        model: Optional model name (uses provider default if not specified)

    Returns:
        bool: True if tool calling is supported
    """
    profile = get_model_profile(None, provider, model or "default")
    return profile.supports_tool_calling


def is_reasoning_model(provider: str, model: str) -> bool:
    """
    Check if a model is a reasoning model (o-series, GPT-5, deepseek-reasoner).

    Reasoning models have special parameter requirements:
    - No temperature (or must be 1)
    - No top_p, frequency_penalty, presence_penalty
    - Support reasoning_effort parameter

    Args:
        provider: Provider name
        model: Model name

    Returns:
        bool: True if model is a reasoning model
    """
    profile = get_model_profile(None, provider, model)
    return profile.is_reasoning_model
