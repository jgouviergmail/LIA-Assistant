"""
Universal LLM Provider Adapter.

Provides a unified interface for creating LLM instances across multiple providers
(OpenAI, Anthropic, DeepSeek, Perplexity, Ollama) using LangChain 1.0's init_chat_model.

Architecture:
- Uses LangChain's init_chat_model() for provider-agnostic instantiation
- Handles provider-specific credential injection
- Supports advanced provider-specific configuration via JSON config strings
- Validates provider/model compatibility (e.g., deepseek-reasoner doesn't support tools)
"""

import json
import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Final, Literal, get_args

from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel

from src.core.config import settings
from src.core.constants import OLLAMA_BASE_URL_ENV

# ADR-245: one seam for every provider. It derives the model's family, narrows
# the ladder with whatever the catalogue declares, reads the stored value as an
# intent and translates -- replacing five per-provider builders whose only
# difference was the kwargs shape they emitted.
from src.core.reasoning_intent import requested_level
from src.domains.llm_config.cache import LLMConfigOverrideCache
from src.domains.llm_config.constants import LLM_PROVIDERS
from src.infrastructure.llm.output_cap import cap_max_tokens
from src.infrastructure.llm.providers.anthropic_kwargs import prepare_anthropic_kwargs
from src.infrastructure.llm.providers.deepseek_limits import capped_max_tokens
from src.infrastructure.llm.providers.ollama_urls import ollama_native_root
from src.infrastructure.llm.providers.qwen_chat import ChatQwenCached
from src.infrastructure.llm.providers.responses_adapter import (
    create_responses_llm,
    is_responses_api_eligible,
)
from src.infrastructure.llm.providers.retry_policy import apply_relaunch_policy
from src.infrastructure.llm.reasoning.profiles import is_deepseek_thinking_model
from src.infrastructure.llm.reasoning.translate import kwargs_for as reasoning_kwargs_for
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

ProviderType = Literal["openai", "anthropic", "deepseek", "perplexity", "ollama", "gemini", "qwen"]

#: Whether every stream of a family names its end in a field LangChain reads as a finish
#: signal (``finish_reason``, or one of the two it derives from it). Measured on the client
#: LIA builds for each one (``test_stream_end_signal.py``). Two families do not: Ollama
#: names its end in ``done_reason`` alone, so the signal would refuse every stream it
#: sends; a question Gemini blocks comes back with no candidate, hence no end at all, and
#: the signal would turn that refusal into a provider failure.
STREAMS_NAME_THEIR_END: Final[Mapping[ProviderType, bool]] = MappingProxyType(
    {
        "openai": True,
        "anthropic": True,
        "deepseek": True,
        "perplexity": True,
        "qwen": True,
        "gemini": False,
        "ollama": False,
    }
)
if set(STREAMS_NAME_THEIR_END) != set(get_args(ProviderType)):
    raise RuntimeError("STREAMS_NAME_THEIR_END must decide every ProviderType, and nothing else")


# What ``_require_api_key`` returns when no key is configured, so the application
# can start without keys. A caller that must fail clearly compares against it.
API_KEY_NOT_CONFIGURED = "NOT_CONFIGURED"

_ENV_FALLBACK: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "perplexity": "PERPLEXITY_API_KEY",
    "gemini": "GOOGLE_GEMINI_API_KEY",
    "ollama": OLLAMA_BASE_URL_ENV,
    "qwen": "QWEN_API_KEY",
}

# Base URLs a deployment may override, per provider. Resolution order:
# 1. ``{PROVIDER}_BASE_URL`` environment variable (per-deployment override)
# 2. Hardcoded default below (vendor's official endpoint)
# Used by the Perplexity and Qwen branches in ``create_llm`` so an admin can
# repoint to a regional endpoint, a self-hosted compatible gateway, or a mock
# server for tests without a code change.
_BASE_URL_DEFAULTS: dict[str, str] = {
    "perplexity": "https://api.perplexity.ai",
    "qwen": "https://dashscope-us.aliyuncs.com/compatible-mode/v1",
    # OpenAI/DeepSeek/Anthropic overrides exist so the installer's DISPOSABLE
    # qualification can run one hermetic fake provider for the whole seeded
    # core (ADR-215/B10-bis). The defaults equal the SDK defaults, so
    # passing them explicitly changes nothing in normal operation, and the
    # installer never exposes an arbitrary-endpoint question (G6 untouched).
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com",
    # Not OpenAI-compatible: the Anthropic SDK appends ``/v1/messages`` itself.
    "anthropic": "https://api.anthropic.com",
}


def _get_base_url(provider: str) -> str:
    """Resolve the base URL of ``provider``'s API.

    Reads ``{PROVIDER}_BASE_URL`` from the environment, falling back to the
    vendor's documented endpoint if unset or empty. Logs a debug record so
    deployments using a custom URL leave a trail.
    """
    import os

    env_var = f"{provider.upper()}_BASE_URL"
    env_value = os.environ.get(env_var, "").strip()
    if env_value:
        logger.debug(
            "provider_base_url_from_env",
            provider=provider,
            env_var=env_var,
            base_url=env_value,
        )
        return env_value

    default = _BASE_URL_DEFAULTS.get(provider)
    if default is None:
        msg = f"No default base_url registered for provider={provider}"
        raise ValueError(msg)
    return default


def _apply_transport_timeout(kwargs: dict[str, Any], timeout_seconds: float | None) -> None:
    """Inject the per-slot transport timeout into the client kwargs (ADR-221).

    The ``timeout`` alias is accepted by all installed SDKs; an explicit
    ``timeout`` already present (the documented ``provider_config`` escape
    hatch) wins over the resolved slot value.
    """
    if timeout_seconds is not None and "timeout" not in kwargs:
        kwargs["timeout"] = timeout_seconds


def _under_slot_policies(
    llm: BaseChatModel, timeout: object, provider: ProviderType
) -> BaseChatModel:
    """Give a built model what every family owes its slot: its silence, its end, its relaunches.

    LangChain's chat classes that watch an async stream cut it after
    ``stream_chunk_timeout`` seconds without a chunk — 120 by default, before the
    stream opens too from langchain-openai 1.8 and langchain-anthropic 1.9 — so a slot
    granted 300 seconds lost a silent stream at 120 (ADR-221: a model call's time is
    its slot's). The bound becomes the timeout the client applies; one written in
    ``provider_config`` stands, and a class that watches nothing is left as it is.

    A stream may also close cleanly before its provider said how it ended, and LangChain
    then hands over what arrived as a complete message. From langchain-core 1.9.3 a model
    that requires a finish signal raises ``IncompleteStreamError`` instead, and no
    integration LIA installs requires one by itself: it is required here of every family
    whose streams name their end (``STREAMS_NAME_THEIR_END``). A value written in
    ``provider_config`` stands: a compatible server that names no end can be exempted.

    Args:
        llm: The model ``create_llm`` built.
        timeout: The timeout its client applies (the slot's, or ``provider_config``'s).
        provider: The family the model belongs to.

    Returns:
        The same model, under the relaunch policy of its family (``retry_policy``).
    """
    declared = getattr(type(llm), "model_fields", ())
    numbered = isinstance(timeout, int | float) and not isinstance(timeout, bool)
    if (
        "stream_chunk_timeout" in declared
        and numbered
        and "stream_chunk_timeout" not in llm.model_fields_set
    ):
        setattr(llm, "stream_chunk_timeout", float(timeout))  # noqa: B010 - a declared field
    if (
        STREAMS_NAME_THEIR_END[provider]
        and "require_finish_signal" in declared
        and "require_finish_signal" not in llm.model_fields_set
    ):
        setattr(llm, "require_finish_signal", True)  # noqa: B010 - a declared field
    return apply_relaunch_policy(llm)


def _merge_extra_body(
    kwargs: dict[str, Any], addition: dict[str, Any], *, existing_wins: bool = False
) -> None:
    """Merge ``addition`` into the client's ``extra_body`` instead of replacing it.

    ``extra_body`` is the one kwarg several sources write to -- the documented
    ``provider_config`` escape hatch and a family's reasoning translation among
    them -- and a plain assignment silently drops whatever the other source put
    there. An empty result leaves the key absent, so a client that received no
    ``extra_body`` before receives none now.

    Args:
        kwargs: The constructor kwargs being assembled (mutated in place).
        addition: Keys to add.
        existing_wins: When True, a key already present keeps its value (the
            ``provider_config`` precedence ``timeout`` and ``stream_usage``
            already have); when False, ``addition`` overrides it.
    """
    existing = dict(kwargs.get("extra_body") or {})
    merged = {**addition, **existing} if existing_wins else {**existing, **addition}
    if merged:
        kwargs["extra_body"] = merged
    else:
        kwargs.pop("extra_body", None)


def environment_key(env_var: str | None) -> str | None:
    """The key the environment holds in ``env_var``; a template placeholder is no key.

    Args:
        env_var: The environment variable, or None when a provider has none.

    Returns:
        The key, or None when the variable is unset, empty or still the
        ``CHANGE_ME…`` placeholder of the example files.
    """
    import os

    value = os.environ.get(env_var, "") if env_var else ""
    return value if value and not value.startswith("CHANGE_ME") else None


def configured_api_key(provider: str) -> str | None:
    """The key ``provider`` runs on: the administration's, else the environment's.

    ONE reading of « LLM Configuration first, then ``_ENV_FALLBACK`` » for every
    provider key — the chat factory (:func:`_require_api_key`) and the Gemini
    embeddings (``gemini_embeddings.resolve_gemini_embedding_key``) both call it
    at every use, so a key entered in the administration needs no restart.

    Args:
        provider: Provider identifier (e.g., "openai", "gemini").

    Returns:
        The decrypted key, or None when neither source holds one.
    """
    return LLMConfigOverrideCache.get_api_key(provider) or environment_key(
        _ENV_FALLBACK.get(provider)
    )


def _require_api_key(provider: str) -> str:
    """Get API key: DB cache first, then .env fallback.

    Resolution order:
    1. DB cache (Admin UI, encrypted at rest)
    2. Environment variable fallback (.env)
    3. Graceful degradation: return placeholder to allow startup without keys

    The first two are :func:`configured_api_key`.

    Args:
        provider: Provider identifier (e.g., "openai", "anthropic").

    Returns:
        Decrypted API key string, or "NOT_CONFIGURED" placeholder if no key is found.
        The placeholder allows the application to start without API keys configured.
        LLM calls will fail at runtime with a clear error until keys are configured
        via Settings > Administration > LLM Configuration.
    """
    key = configured_api_key(provider)
    if key:
        return key

    # 3. Graceful degradation: allow startup without API keys
    # Users can configure keys post-launch via Settings > Administration > LLM Configuration
    provider_label = LLM_PROVIDERS.get(provider, provider)
    env_hint = _ENV_FALLBACK.get(provider, "UNKNOWN")
    logger.warning(
        "api_key_not_configured",
        provider=provider_label,
        env_var=env_hint,
        hint="Configure via Settings > Administration > LLM Configuration or set environment variable",
    )
    return API_KEY_NOT_CONFIGURED


class ProviderAdapter:
    """
    Universal adapter for creating LLM instances across multiple providers.

    Supports:
    - OpenAI: Standard provider with full feature support
    - Anthropic: Claude models with thinking mode support
    - DeepSeek: Cost-effective provider (deepseek-chat supports tools, deepseek-reasoner doesn't)
    - Perplexity: Search-augmented models via OpenAI-compatible API
    - Ollama: Local deployment via OpenAI-compatible API
    - Gemini: Google AI models (the catalogue lists the ones Google still serves)
    - Qwen: Alibaba Cloud models via DashScope OpenAI-compatible API
    """

    @staticmethod
    def create_llm(
        provider: ProviderType,
        model: str,
        temperature: float,
        max_tokens: int,
        streaming: bool,
        llm_type: str,
        timeout_seconds: float | None = None,
        **kwargs: Any,
    ) -> BaseChatModel:
        """
        Create LLM instance with provider-specific configuration.

        Args:
            provider: Provider type (openai, anthropic, deepseek, perplexity, ollama)
            model: Model identifier (e.g., "gpt-4.1-nano", "claude-sonnet-4-5")
            temperature: Temperature parameter (0.0-2.0)
            max_tokens: Maximum tokens to generate
            streaming: Enable streaming responses
            llm_type: LLM type for context (router, response, planner)
            timeout_seconds: Per-attempt transport timeout applied to the
                client (ADR-221). The ``timeout`` alias is accepted by all
                installed SDKs (openai/deepseek ``request_timeout``,
                anthropic ``default_request_timeout``, gemini ``timeout``).
                None keeps the SDK default.
            **kwargs: Additional provider-specific parameters (top_p, frequency_penalty, etc.)

        Returns:
            BaseChatModel: Configured LLM instance

        Raises:
            ValueError: If provider/model combination is invalid or unsupported
            Exception: If LLM instantiation fails (API key issues, network errors, etc.)

        Example:
            >>> llm = ProviderAdapter.create_llm(
            ...     provider="anthropic",
            ...     model="claude-sonnet-4-5",
            ...     temperature=0.5,
            ...     max_tokens=4096,
            ...     streaming=True,
            ...     llm_type="response"
            ... )
        """
        logger.info(
            "creating_llm",
            provider=provider,
            model=model,
            llm_type=llm_type,
            temperature=temperature,
            streaming=streaming,
        )

        # The slot's context window (ADR-278) is a LIA notion, NOT a provider
        # kwarg: only Ollama can express it (`num_ctx`), and every other SDK
        # rejects it. Consumed HERE, like `provider_config` below, so no branch
        # can forward it by accident — it reached `model_kwargs` on five
        # providers and killed every call at request time with
        # « AsyncCompletions.create() got an unexpected keyword argument
        # 'context_window' », whether or not an operator had set one (the
        # factory always passes the key, `None` included).
        context_window = kwargs.pop("context_window", None)

        # The output budget the model accepts (output_cap.py), once for every
        # branch below: a slot resolution arrives already capped, a caller that
        # passed a budget of its own is held to the same rule here.
        max_tokens = cap_max_tokens(provider, model, max_tokens, llm_type=llm_type)

        # Load advanced provider config (JSON string from LLMAgentConfig)
        provider_config_json = kwargs.pop("provider_config", None) or "{}"
        provider_config = ProviderAdapter._parse_provider_config(provider_config_json, llm_type)
        kwargs.update(provider_config)

        # ADR-221 (ex-F2): the resolved per-slot timeout reaches EVERY client.
        # Set before dispatch so the dedicated constructors (deepseek, gemini)
        # and the init_chat_model paths all receive it.
        _apply_transport_timeout(kwargs, timeout_seconds)

        # Validate provider/model compatibility
        ProviderAdapter._validate_provider_model(provider, model, llm_type)

        # Providers whose SDK LIA drives directly rather than through
        # ``init_chat_model`` (see ``_create_with_dedicated_client``).
        dedicated = ProviderAdapter._create_with_dedicated_client(
            provider=provider,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=streaming,
            context_window=context_window,
            kwargs=kwargs,
        )
        if dedicated is not None:
            return _under_slot_policies(dedicated, kwargs.get("timeout"), provider)

        # Prepare provider-specific configuration
        # Phase 6: Pass streaming flag for stream_options injection (OpenAI)
        # Phase X: Pass model for reasoning model detection and parameter filtering
        provider_for_init, additional_kwargs, temperature_override = (
            ProviderAdapter._prepare_provider_config(
                provider=provider,
                model=model,
                temperature=temperature,
                streaming=streaming,
                **kwargs,
            )
        )

        # Use temperature override if reasoning model filtering modified it
        # Sentinel value "__OMIT__" means omit the parameter entirely
        if temperature_override == "__OMIT__":
            final_temperature = None
        elif temperature_override is not None:
            final_temperature = temperature_override
        else:
            final_temperature = temperature

        # Cap max_tokens based on provider limits
        # OpenAI models have varying limits: gpt-4.1-mini=16384, gpt-4.1=32768, etc.
        # Use conservative limit of 16384 for mini models, 32768 for others
        if provider == "openai":
            is_mini_model = "mini" in model.lower() or "nano" in model.lower()
            openai_max_tokens_limit = 16384 if is_mini_model else 32768
            if max_tokens > openai_max_tokens_limit:
                logger.warning(
                    "openai_max_tokens_capped",
                    requested=max_tokens,
                    capped_to=openai_max_tokens_limit,
                    model=model,
                    msg=f"max_tokens={max_tokens} exceeds OpenAI limit for {model}, capped to {openai_max_tokens_limit}",
                )
                max_tokens = openai_max_tokens_limit

        # Create LLM using init_chat_model (LangChain 1.0+)
        try:
            if provider == "qwen":
                # The same ChatOpenAI init_chat_model would build, plus DashScope's
                # explicit cache markers and its write count (ADR-309).
                llm = ChatQwenCached(
                    model=model,
                    temperature=final_temperature,
                    max_tokens=max_tokens,
                    streaming=streaming,
                    **additional_kwargs,
                )
            else:
                llm = init_chat_model(
                    model=model,
                    model_provider=provider_for_init,
                    temperature=final_temperature,
                    max_tokens=max_tokens,
                    streaming=streaming,
                    **additional_kwargs,
                )

            logger.info(
                "llm_created_successfully",
                provider=provider,
                model=model,
                llm_type=llm_type,
            )

            # Spec 2026-10-21 E2: one relaunch policy for every family (retry_policy.py).
            return _under_slot_policies(llm, kwargs.get("timeout"), provider)

        except Exception as e:
            logger.error(
                "llm_creation_failed",
                provider=provider,
                model=model,
                llm_type=llm_type,
                error=str(e),
                error_type=type(e).__name__,
                exc_info=True,
            )
            raise

    @staticmethod
    def _create_with_dedicated_client(
        *,
        provider: ProviderType,
        model: str,
        temperature: float,
        max_tokens: int,
        streaming: bool,
        context_window: int | None,
        kwargs: dict[str, Any],
    ) -> BaseChatModel | None:
        """Build the LLM for a provider LIA drives through its own SDK.

        Four providers are not reached through ``init_chat_model``: DeepSeek and
        Gemini have official integrations, Ollama a native client whose ``think``
        / ``num_ctx`` / ``format`` the OpenAI-compatible bridge cannot express
        (ADR-267), and eligible OpenAI models take the Responses API for its
        cache behaviour. Kept as ONE dispatch so ``create_llm`` reads as a
        pipeline rather than a chain of provider special cases.

        Args:
            provider: Provider type.
            model: Model identifier.
            temperature: Temperature parameter.
            max_tokens: Output cap.
            streaming: Whether streaming is enabled.
            context_window: The slot's window (ADR-278). Named explicitly rather
                than left in ``kwargs``: only the Ollama branch can express it,
                and a value travelling in the generic channel is a value every
                other branch forwards to an SDK that refuses it.
            kwargs: The remaining provider parameters (consumed by the builders).

        Returns:
            The client, or None when the provider goes through ``init_chat_model``.
        """
        if provider == "deepseek":
            return ProviderAdapter._create_deepseek_llm(
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                streaming=streaming,
                **kwargs,
            )
        if provider == "gemini":
            return ProviderAdapter._create_gemini_llm(
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                streaming=streaming,
                **kwargs,
            )
        if provider == "ollama":
            return ProviderAdapter._create_ollama_llm(
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                context_window=context_window,
                **kwargs,
            )
        if provider == "openai" and is_responses_api_eligible(model):
            return ProviderAdapter._create_openai_responses_llm(
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                streaming=streaming,
                **kwargs,
            )
        return None

    @staticmethod
    def _create_openai_responses_llm(
        model: str, temperature: float, max_tokens: int, streaming: bool, **kwargs: Any
    ) -> BaseChatModel:
        """
        Create OpenAI LLM using Responses API for enhanced caching.

        The Responses API provides 40-80% better cache utilization compared
        to Chat Completions. Automatic fallback to Chat Completions if the
        Responses API is unavailable (404 errors, regional restrictions).

        Args:
            model: OpenAI model name (gpt-4.1-mini, gpt-5, etc.)
            temperature: Temperature parameter
            max_tokens: Maximum tokens to generate
            streaming: Enable streaming
            **kwargs: Additional parameters (top_p, etc.)

        Returns:
            ChatOpenAICached: native ChatOpenAI (Responses API) with cache routing.
        """
        # Translate the intent into the string effort the native model expects
        # (via the one shared seam, ADR-245).
        reasoning_value = kwargs.pop("reasoning_effort", None)
        reasoning_kwargs = reasoning_kwargs_for("openai", model, reasoning_value)
        reasoning_effort = reasoning_kwargs.get("reasoning_effort")

        top_p = kwargs.pop("top_p", 1.0)

        # frequency_penalty / presence_penalty are not used on the Responses API
        # path (and ignored for reasoning models). Pop + log non-default values so
        # the contract stays explicit (same behaviour as before).
        freq_penalty = kwargs.pop("frequency_penalty", None)
        pres_penalty = kwargs.pop("presence_penalty", None)
        if freq_penalty and freq_penalty != 0:
            logger.debug(
                "responses_llm_frequency_penalty_dropped",
                model=model,
                frequency_penalty=freq_penalty,
                msg=f"frequency_penalty={freq_penalty} not used on Responses API path, dropped",
            )
        if pres_penalty and pres_penalty != 0:
            logger.debug(
                "responses_llm_presence_penalty_dropped",
                model=model,
                presence_penalty=pres_penalty,
                msg=f"presence_penalty={pres_penalty} not used on Responses API path, dropped",
            )

        return create_responses_llm(
            model=model,
            api_key=_require_api_key("openai"),
            organization=settings.openai_organization_id or None,
            temperature=temperature,
            max_tokens=max_tokens,
            top_p=top_p,
            streaming=streaming,
            reasoning_effort=reasoning_effort,
            base_url=_get_base_url("openai"),
            # ADR-221: the per-slot transport timeout applies here too — the
            # explicit signature would otherwise drop the kwarg silently. So would
            # it the two stream settings an operator may write for a slot, which
            # ``_under_slot_policies`` leaves standing on every family.
            timeout=kwargs.pop("timeout", None),
            stream_chunk_timeout=kwargs.pop("stream_chunk_timeout", None),
            require_finish_signal=kwargs.pop("require_finish_signal", None),
        )

    @staticmethod
    def _create_ollama_llm(
        model: str,
        temperature: float,
        max_tokens: int,
        context_window: int | None = None,
        **kwargs: Any,
    ) -> BaseChatModel:
        """Create an Ollama LLM through the native client (ADR-267).

        Resolves what only the adapter knows -- the credential (the Ollama
        "key" IS the server URL), the configured context window and what the
        server said about this tag at discovery -- and hands the rest to
        ``ollama_chat``, which owns the client. Nothing about the wire format
        lives here.

        Args:
            model: Ollama tag (e.g. ``qwen3.8:27b``).
            temperature: Sampling temperature.
            max_tokens: Output cap, sent as ``num_predict``.
            context_window: The slot's window (ADR-278), sent as ``num_ctx`` —
                what LIA accounts with is what LIA requests (ADR-267). None
                falls back to what the server said about this tag.
            **kwargs: ``top_p``, ``timeout``, ``reasoning_effort`` and the
                ``provider_config`` escape hatch.

        Returns:
            A configured ``ChatOllamaTraced`` -- ``ChatOllama`` publishing what
            it sends, so the Article-12 register reads the call (ADR-263 lot 7).

        Raises:
            ImportError: If ``langchain-ollama`` is not installed.
        """
        try:
            from src.infrastructure.llm.providers.ollama_chat import create_ollama_llm
        except ImportError as e:
            logger.error(
                "ollama_import_failed",
                error=str(e),
                msg="Install langchain-ollama: pip install langchain-ollama",
            )
            raise ImportError(
                "langchain-ollama is not installed. Install it with: pip install langchain-ollama"
            ) from e

        from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

        return create_ollama_llm(
            model=model,
            base_url=ollama_native_root(_require_api_key("ollama")),
            temperature=temperature,
            max_tokens=max_tokens,
            configured_num_ctx=context_window,
            caps=ModelCapabilitiesCache.get(model),
            **kwargs,
        )

    @staticmethod
    def _create_deepseek_llm(
        model: str, temperature: float, max_tokens: int, streaming: bool, **kwargs: Any
    ) -> BaseChatModel:
        """
        Create DeepSeek LLM using official langchain-deepseek integration.

        Prompt caching: DeepSeek uses automatic server-side FP8 KV cache (no API flag needed).

        DeepSeek model families:
        - V3 ``deepseek-chat`` / ``deepseek-reasoner`` (legacy, slated for
          deprecation; ``deepseek-chat`` already routes to V4-flash on the
          backend per upstream community confirmation).
        - The thinking-toggle family -- ``deepseek-flash`` (the current name,
          DeepSeek-V4.1-Flash), ``deepseek-v4-pro`` and the retired
          ``deepseek-v4-flash`` aliases -- declared ONCE in
          ``reasoning/profiles.py``: same model invoked with or without
          thinking mode via the ``thinking.type`` extra-body field. Thinking
          is enabled by default, at effort ``high``, and its tokens count
          INSIDE ``max_tokens`` (measured 2026-09-12: a 150-token budget came
          back as 150 reasoning tokens and an empty answer). Sampling
          parameters (``temperature``, ``top_p``, ``frequency_penalty``,
          ``presence_penalty``) are silently ignored when thinking is on.

        Reasoning effort mapping (LIA's ladder → DeepSeek API, ``translate.py``):
        - ``none`` → ``thinking.type=disabled`` (no thinking)
        - ``low`` / ``high`` / ``max`` → ``thinking.type=enabled, reasoning_effort=<level>``
        - any other stored level is coerced onto that ladder, counted and logged

        We use a local ``ChatDeepSeekPatched`` subclass that round-trips
        ``reasoning_content`` between turns — required by the V4 API
        whenever tools are bound (otherwise: ``400 invalid_request_error``).
        See ``_deepseek_patched.py`` for the full rationale.

        Args:
            model: DeepSeek model name (``deepseek-flash``, ``deepseek-v4-pro``,
                the retired ``deepseek-v4-flash``, or the V3 ``deepseek-chat`` /
                ``deepseek-reasoner``)
            temperature: Temperature parameter
            max_tokens: Maximum tokens to generate
            streaming: Enable streaming
            **kwargs: Additional parameters

        Returns:
            ChatDeepSeekPatched: Configured DeepSeek LLM instance

        Raises:
            ImportError: If langchain-deepseek is not installed
        """
        try:
            from src.infrastructure.llm.providers._deepseek_patched import (
                ChatDeepSeekPatched,
            )
        except ImportError as e:
            logger.error(
                "deepseek_import_failed",
                error=str(e),
                msg="Install langchain-deepseek: pip install langchain-deepseek",
            )
            raise ImportError(
                "langchain-deepseek is not installed. "
                "Install it with: pip install langchain-deepseek"
            ) from e

        # ONE declaration of the family (profiles.py): a private prefix test
        # here missed ``deepseek-flash`` while the rule table missed it too.
        is_thinking_family = is_deepseek_thinking_model(model)
        is_reasoner_v3 = "reasoner" in model and not is_thinking_family
        reasoning_value = kwargs.pop("reasoning_effort", None)

        # Thinking mode (V4 and V4.1): delegate to the single reasoning seam
        # (ADR-245). The family ladder is (none, low, high, max) and the write
        # path only ever stores one of those, so the translator emits the API
        # shape directly; a level from a stale row is coerced, counted and logged.
        if is_thinking_family:
            thinking_kwargs = reasoning_kwargs_for("deepseek", model, reasoning_value)
            _merge_extra_body(kwargs, thinking_kwargs.pop("extra_body", {}))
            kwargs.update(thinking_kwargs)  # adds top-level reasoning_effort when applicable
            extra_body: dict[str, Any] = kwargs.get("extra_body") or {}

            # When thinking is enabled, sampling params are silently ignored by
            # the API — strip them locally for honesty.
            if extra_body.get("thinking", {}).get("type") == "enabled":
                for param in ("top_p", "frequency_penalty", "presence_penalty"):
                    kwargs.pop(param, None)
                logger.info(
                    "deepseek_v4_thinking_configured",
                    model=model,
                    requested_level=requested_level(reasoning_value),
                    api_effort=kwargs.get("reasoning_effort"),
                    msg="V4 thinking enabled — sampling params stripped",
                )

        # V3 deepseek-reasoner (R1): no sampling parameters supported by the API
        if is_reasoner_v3:
            for param in ("top_p", "frequency_penalty", "presence_penalty"):
                kwargs.pop(param, None)
            logger.info(
                "deepseek_reasoner_params_filtered",
                model=model,
                msg="deepseek-reasoner does not support sampling parameters (temperature, top_p, penalties): omitted",
            )

        # Output ceiling per family (deepseek_limits.py): the catalogue row for
        # the thinking family, the documented V3 figures otherwise.
        max_tokens = capped_max_tokens(
            model, max_tokens, thinking_family=is_thinking_family, reasoner_v3=is_reasoner_v3
        )

        # ADR-220: ask for usage on streamed responses. Applied per-request by
        # _should_stream_usage (streamed only), so non-streamed calls are
        # unaffected. Without it the request omits stream_options and
        # accounting depends on DeepSeek sending usage unrequested (ex-F1).
        # Popped, not passed literally: an explicit value in the
        # provider_config escape hatch wins (same precedence as `timeout`),
        # and a duplicate keyword would crash the constructor.
        stream_usage = kwargs.pop("stream_usage", True)

        if is_reasoner_v3:
            # Temperature not supported for deepseek-reasoner V3 — omit entirely
            return ChatDeepSeekPatched(
                model=model,
                max_tokens=max_tokens,
                streaming=streaming,
                stream_usage=stream_usage,
                api_key=_require_api_key("deepseek"),
                api_base=_get_base_url("deepseek"),
                **kwargs,
            )

        return ChatDeepSeekPatched(
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=streaming,
            stream_usage=stream_usage,
            api_key=_require_api_key("deepseek"),
            api_base=_get_base_url("deepseek"),
            **kwargs,
        )

    @staticmethod
    def _create_gemini_llm(
        model: str, temperature: float, max_tokens: int, streaming: bool, **kwargs: Any
    ) -> BaseChatModel:
        """
        Create Gemini LLM using official langchain-google-genai integration.

        Prompt caching: implicit, automatic, and read back only when a request
        shares a long identical prefix with a recent one. The documented minimum is
        4,096 tokens on the Gemini 3.x Flash models, but measured 2026-09-23 on
        gemini-3.7-flash no request of 10.3K tokens or less ever read one (four
        request shapes, eleven attempts, gaps of 3 to 15 s), while 17.8K-token
        requests read ~12.3K (ADR-309). Explicit caching is a separate
        ``cachedContents`` resource with an hourly storage price (not used here).

        Which Gemini models exist, what they accept and what they cost is not
        restated here: the catalogue (``llm_models``) and the tariff table hold
        it, aligned on Google's own pages (migration ``70fd39bf9e8d``). Gemini
        3.x reasons by ``thinking_level``, Gemini 2.5 by ``thinking_budget``.

        Args:
            model: Gemini model name (e.g., "gemini-3.8-flash", "gemini-2.5-flash")
            temperature: Temperature parameter (0.0-2.0)
            max_tokens: Maximum tokens to generate
            streaming: Enable streaming
            **kwargs: Additional parameters

        Returns:
            ChatGeminiNoAfc: Configured Gemini LLM instance (the SDK's automatic
            function calling off — LangGraph runs every tool)

        Raises:
            ImportError: If langchain-google-genai is not installed
        """
        try:
            from src.infrastructure.llm.providers.gemini_chat import ChatGeminiNoAfc
        except ImportError as e:
            logger.error(
                "gemini_import_failed",
                error=str(e),
                msg="Install langchain-google-genai: pip install langchain-google-genai",
            )
            raise ImportError(
                "langchain-google-genai is not installed. "
                "Install it with: pip install langchain-google-genai"
            ) from e

        # Remove parameters not supported by Gemini
        kwargs.pop("frequency_penalty", None)  # Not supported
        kwargs.pop("presence_penalty", None)  # Not supported

        # Reasoning: delegate to typed builder.
        # Gemini 2.5 uses thinking_budget (int), Gemini 3.x uses thinking_level
        # (string enum). The seam dispatches on the model's derived family.
        # NO silent medium→low remapping — the matrix exposes only what each
        # model accepts.
        reasoning_value = kwargs.pop("reasoning_effort", None)
        gemini_kwargs = reasoning_kwargs_for("gemini", model, reasoning_value)
        kwargs.update(gemini_kwargs)
        if gemini_kwargs:
            logger.info(
                "gemini_thinking_configured",
                model=model,
                reasoning_kwargs=gemini_kwargs,
            )

        # Extract top_p (Gemini supports it natively via ChatGoogleGenerativeAI)
        top_p = kwargs.pop("top_p", None)

        # Only pass top_p if explicitly set (None is not handled by some providers)
        optional_kwargs: dict[str, Any] = {}
        if top_p is not None:
            optional_kwargs["top_p"] = top_p

        return ChatGeminiNoAfc(
            model=model,
            temperature=temperature,
            max_output_tokens=max_tokens,
            streaming=streaming,
            google_api_key=_require_api_key("gemini"),
            **optional_kwargs,
            **kwargs,
        )

    @staticmethod
    def _prepare_provider_config(
        provider: ProviderType,
        model: str,
        temperature: float,
        streaming: bool = False,
        **kwargs: Any,
    ) -> tuple[str, dict[str, Any], float | str | None]:
        """
        Prepare provider-specific configuration for init_chat_model.

        Handles:
        - API key injection per provider
        - Base URL override for Perplexity / Qwen
        - Provider name mapping (Perplexity / Qwen use the OpenAI SDK; Ollama
          has its own native constructor since ADR-267)
        - Phase 6: Token metadata during streaming (OpenAI stream_options)
        - Phase X: Reasoning model parameter filtering (OpenAI GPT-5/o-series)
        - ADR-245: EVERY branch routes ``reasoning_effort`` through the one seam
          (``kwargs_for``); the intent object itself never reaches a client

        Args:
            provider: Provider type
            model: Model identifier (needed for reasoning model detection)
            temperature: Temperature value (needed for reasoning model validation)
            streaming: Whether streaming is enabled
            **kwargs: Additional parameters to merge

        Returns:
            Tuple of (provider_name_for_init, merged_kwargs, temperature_override)
            temperature_override:
                - None: no change, use original temperature
                - float: use this temperature value
                - "__OMIT__": omit temperature parameter (for reasoning models)
        """
        additional_kwargs = kwargs.copy()
        temperature_override = None  # Track if we need to override temperature

        # Perplexity: OpenAI-compatible API with custom base_url
        # Prompt caching: N/A (Perplexity does not expose a caching API)
        # base_url is overridable via PERPLEXITY_BASE_URL env var.
        # Usage accounting: deliberately NOT requested (ADR-220 "excluded" —
        # runs on the END USER's own key; requesting usage would bill LIA for
        # spend it does not carry, and four sonar models have ACTIVE price
        # rows in the seed).
        if provider == "perplexity":
            additional_kwargs["base_url"] = _get_base_url("perplexity")
            additional_kwargs["openai_api_key"] = _require_api_key("perplexity")
            provider_for_init = "openai"

            # Reasoning: the one seam (ADR-245). The sonar reasoning tier
            # renders ``reasoning_effort``; every other sonar model resolves to
            # no family and nothing is sent. Same defect as the Ollama branch
            # until 2026-09-05: the stored intent object reached the client.
            reasoning_value = additional_kwargs.pop("reasoning_effort", None)
            perplexity_reasoning = reasoning_kwargs_for("perplexity", model, reasoning_value)
            additional_kwargs.update(perplexity_reasoning)
            if perplexity_reasoning:
                logger.info(
                    "perplexity_reasoning_configured",
                    model=model,
                    reasoning_effort=perplexity_reasoning.get("reasoning_effort"),
                )

        # Qwen (Alibaba Cloud): OpenAI-compatible API via DashScope
        # Prompt caching: an implicit cache on the models that have one (≥1,024
        # tokens); Qwen 3.5 / 3.6 have none and are marked explicitly by
        # ChatQwenCached (qwen_chat.py, ADR-309).
        # base_url is overridable via QWEN_BASE_URL env var (e.g. swap us → cn region).
        elif provider == "qwen":
            additional_kwargs["base_url"] = _get_base_url("qwen")
            additional_kwargs["openai_api_key"] = _require_api_key("qwen")
            provider_for_init = "openai"

            # Ask for token usage on streamed responses (ADR-220). The
            # first-class ``stream_usage`` field is applied per-request by
            # ``_should_stream_usage`` — streamed requests only — so
            # DashScope's rejection of ``stream_options`` on ``stream=false``
            # cannot recur (the old ``model_kwargs`` shape polluted every
            # request and needed an ``if streaming`` guard). setdefault: an
            # explicit provider_config value wins (same precedence as timeout).
            additional_kwargs.setdefault("stream_usage", True)

            # Reasoning: delegate to the single seam (ADR-245). The Qwen
            # family expresses a toggle plus an optional token budget, and the
            # translator emits that extra_body shape; nothing here maps an enum
            # string to a budget any more.
            reasoning_value = additional_kwargs.pop("reasoning_effort", None)
            qwen_kwargs = reasoning_kwargs_for("qwen", model, reasoning_value)
            qwen_extra = qwen_kwargs.get("extra_body", {})
            if qwen_extra:
                _merge_extra_body(additional_kwargs, qwen_extra)
                logger.info(
                    "qwen_thinking_configured",
                    model=model,
                    request_extras=qwen_extra,
                )

            # Qwen does NOT support frequency_penalty
            additional_kwargs.pop("frequency_penalty", None)

        # OpenAI: Standard provider (fallback path — eligible models use Responses API above)
        # Prompt caching: Handled by Responses API (store=True) for eligible models;
        # this fallback path uses Chat Completions which has automatic server-side caching
        elif provider == "openai":
            additional_kwargs["openai_api_key"] = _require_api_key("openai")
            # Overridable via OPENAI_BASE_URL (hermetic qualification only;
            # the default equals the SDK default).
            additional_kwargs["base_url"] = _get_base_url("openai")

            # Inject OpenAI Organization ID if configured (required for GPT-5 streaming)
            # Use default_headers to inject OpenAI-Organization header
            if settings.openai_organization_id:
                additional_kwargs["default_headers"] = {
                    "OpenAI-Organization": settings.openai_organization_id
                }
                logger.info(
                    "openai_organization_configured",
                    organization_id=settings.openai_organization_id[:8]
                    + "***",  # Redact for security
                    msg="Using OpenAI-Organization header for GPT-5/verified org access",
                )

            provider_for_init = "openai"

            # Ask for token usage on streamed responses (ADR-220). Unconditional
            # on purpose: ``_should_stream_usage`` applies it to streamed
            # requests only, so non-streamed calls are unaffected — and a slot
            # LangGraph force-streams internally still gets its usage counted.
            # setdefault: an explicit provider_config value wins (same
            # precedence as timeout).
            additional_kwargs.setdefault("stream_usage", True)

            # Reasoning Models Filter: Remove unsupported parameters
            # GPT-5, o1, o3, o4-mini models do NOT support sampling parameters.
            # DB-authoritative when known: a model whose name matches the
            # legacy regex but whose ``is_reasoning_model`` was disabled by
            # an admin in Tarification LLM Texte must be treated as a
            # standard model. The regex remains the fallback for unknown /
            # not-yet-seeded models.
            from src.infrastructure.llm.model_capabilities_cache import (
                is_reasoning_model as resolve_is_reasoning_model,
            )

            # ONE predicate, shared with the Responses adapter. This branch is
            # the FALLBACK: every real OpenAI model leaves through
            # `_create_with_dedicated_client` before reaching it (measured
            # 2026-09-06 — only `o0`, which does not exist, still lands here).
            # Two copies of the same question, only one of them running, is how
            # a fix lands on the branch nobody executes.
            is_reasoning_model = resolve_is_reasoning_model(model)

            # gpt-5.1/5.2+ at level "none" behave as standard models (sampling
            # params allowed). ``requested_level`` reads the level off whatever
            # shape reached here -- an intent, or a legacy row on an instance
            # that has not migrated yet.
            reasoning_effort_str = requested_level(additional_kwargs.get("reasoning_effort"))
            is_gpt51_plus_none = (
                is_reasoning_model
                and bool(re.match(r"^gpt-5\.[1-9]", model, re.IGNORECASE))
                and reasoning_effort_str == "none"
            )

            if is_reasoning_model and not is_gpt51_plus_none:
                # Remove unsupported sampling parameters for reasoning models
                unsupported_params = ["top_p", "frequency_penalty", "presence_penalty"]
                removed_params = []

                for param in unsupported_params:
                    if param in additional_kwargs:
                        removed_params.append(f"{param}={additional_kwargs.pop(param)}")

                if removed_params:
                    logger.info(
                        "reasoning_model_params_filtered",
                        model=model,
                        removed=removed_params,
                        msg=(
                            f"Reasoning model {model} does not support sampling parameters: "
                            f"{', '.join(removed_params)}. "
                            "These were automatically removed to prevent API errors."
                        ),
                    )

                # Temperature validation: must be 1 or omitted for reasoning models
                if temperature is not None and temperature != 1.0:
                    logger.warning(
                        "reasoning_model_temperature_fixed",
                        model=model,
                        requested_temperature=temperature,
                        msg=(
                            f"Reasoning model {model} requires temperature=1 or omitted. "
                            f"Requested temperature={temperature} will be omitted."
                        ),
                    )
                    # Use sentinel to signal temperature should be omitted
                    temperature_override = "__OMIT__"

            # Reasoning Effort: extract via the typed builder. Validation upstream
            # guarantees the value matches the model — if a non-reasoning model
            # somehow has reasoning_effort set, the builder returns {} (None
            # input) so this is a no-op. The legacy regex-based filter is removed
            # because validation is now strict at the service / boot layer.
            reasoning_value = additional_kwargs.pop("reasoning_effort", None)
            openai_reasoning = reasoning_kwargs_for("openai", model, reasoning_value)
            additional_kwargs.update(openai_reasoning)
            if openai_reasoning:
                logger.info(
                    "reasoning_effort_configured",
                    model=model,
                    reasoning_effort=openai_reasoning.get("reasoning_effort"),
                )

        elif provider == "anthropic":
            # What each Claude generation accepts (ADR-306): anthropic_kwargs.py.
            additional_kwargs["anthropic_api_key"] = _require_api_key("anthropic")
            # Overridable via ANTHROPIC_BASE_URL (hermetic qualification only;
            # the default equals the SDK's own).
            additional_kwargs["base_url"] = _get_base_url("anthropic")
            provider_for_init = "anthropic"
            sent = prepare_anthropic_kwargs(model, temperature, additional_kwargs)
            temperature_override = "__OMIT__" if sent is None else sent

        else:
            raise ValueError(f"Unsupported provider: {provider}")

        return provider_for_init, additional_kwargs, temperature_override

    @staticmethod
    def _parse_provider_config(config_json: str, llm_type: str) -> dict[str, Any]:
        """
        Parse advanced provider configuration from JSON string.

        The JSON string comes from LLMAgentConfig.provider_config (code defaults
        or DB override via admin UI).

        Args:
            config_json: JSON string with provider-specific config
            llm_type: LLM type for logging context

        Returns:
            dict: Parsed configuration dict (empty if invalid JSON)
        """
        try:
            return json.loads(config_json)
        except json.JSONDecodeError as e:
            logger.warning(
                "invalid_provider_config_json",
                llm_type=llm_type,
                config_json=config_json,
                error=str(e),
            )
            return {}

    @staticmethod
    def _validate_provider_model(provider: ProviderType, model: str, llm_type: str) -> None:
        """
        Validate provider/model combination for compatibility.

        Validation rules:
        - deepseek-reasoner: Does NOT support tools or structured output
          → Reject for the mail writer (requires tools)
          → Warn for router/planner (requires structured output or JSON mode)
        - Ollama/Perplexity: Model-dependent tool support
          → Warn for the mail writer

        Args:
            provider: Provider type
            model: Model name
            llm_type: LLM type

        Raises:
            ValueError: If combination is incompatible
        """
        # The slots whose model is expected to call tools
        tool_using_agents = {"email_agent", "emails_agent"}

        # DeepSeek-Reasoner validation
        if provider == "deepseek" and model == "deepseek-reasoner":
            if llm_type in tool_using_agents:
                raise ValueError(
                    f"{llm_type} requires tool support. "
                    "deepseek-reasoner does NOT support tools. "
                    "Use deepseek-chat instead."
                )

            if llm_type in ["router", "planner"]:
                logger.warning(
                    "deepseek_reasoner_no_structured_output",
                    llm_type=llm_type,
                    msg="deepseek-reasoner does NOT support structured output. "
                    f"{llm_type} may fail if it requires structured output. "
                    "Consider using deepseek-chat instead.",
                )

        # Ollama/Perplexity tool support warning
        if provider in ["ollama", "perplexity"] and llm_type in tool_using_agents:
            logger.warning(
                "provider_model_dependent_tool_support",
                provider=provider,
                model=model,
                llm_type=llm_type,
                msg=f"{provider} has model-dependent tool support. "
                f"Verify that {model} supports tool calling for {llm_type}.",
            )
