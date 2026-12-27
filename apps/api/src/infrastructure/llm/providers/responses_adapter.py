"""OpenAI Responses API adapter — native ``ChatOpenAI`` + prompt-cache routing.

History: this module previously shipped a ~1800-line custom ``ResponsesLLM``
(BaseChatModel subclass) that reimplemented message conversion, streaming,
structured output, tool calling and usage extraction by hand — a workaround for
gaps in ``langchain-openai`` circa v1.0.0 (2026-03). Those gaps are gone:
``langchain-openai>=1.1`` ``ChatOpenAI(use_responses_api=True,
output_version="responses/v1")`` natively provides Responses-API caching,
multi-turn, native tool calls, structured output, reasoning-summary streaming
and standard ``usage_metadata`` — all validated on the real path in dev.

What remains genuinely custom (and worth keeping) is LIA's **prompt-cache
handling**, both halves keyed on the *static prefix* of system prompts (before
the dynamic-context marker): a ``prompt_cache_key`` hashed from it, so requests
of the same prompt type share a key and hit the prefix cache, and -- on the
models that cache by breakpoint (GPT-5.6, GPT-6) -- a breakpoint at its end,
without which every call rewrites its whole prompt at 1.25x
(``providers/openai_payload.py``, ADR-306). The native ``ChatOpenAI`` can derive
neither from the messages on its own, so we keep a thin subclass
(:class:`ChatOpenAICached`, ~1 method) that applies both to each request
payload. Everything else is standard.

NOTE (documented trade-off): the thin subclass exists for that cache handling alone.
Without it the automatic prefix cache of the models before GPT-5.6 would still work
without an explicit key, but GPT-5.6 and GPT-6 would pay the write surcharge on every
call and read nothing.

A function tool bound here says ``strict: false`` unless it names its mode: the
library's default since langchain-openai 1.8, kept on a measurement (ADR-404 amendment
2026-12-23). Sent without the key, the Responses API turns a tool strict whenever its
schema allows it and makes every parameter required: on LIA's tools the model then
wrote every optional parameter of every call and chose values nobody gave.

References:
    - https://platform.openai.com/docs/api-reference/responses
    - langchain-openai ChatOpenAI: use_responses_api / output_version / reasoning
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from langchain_core.messages import BaseMessage, SystemMessage
from langchain_openai import ChatOpenAI

from src.core.constants import DYNAMIC_CONTEXT_MARKER
from src.infrastructure.llm.model_capabilities_cache import is_reasoning_model
from src.infrastructure.llm.providers.openai_payload import shape_openai_payload
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


# Responses API eligibility: pattern-based detection instead of a hardcoded list.
# All GPT-4.1+, GPT-5.x, GPT-6 and o-series models support the Responses API; only
# legacy models (gpt-4o, gpt-4-turbo, gpt-3.5) do NOT. GPT-6 MUST take it: on Chat
# Completions it accepts function calling only with ``reasoning_effort=none``.
_RESPONSES_API_PATTERN = re.compile(r"^(gpt-4\.1|gpt-5|gpt-6|o[1-9])", re.IGNORECASE)

# Max static-prefix length hashed for the cache key (covers static instructions +
# semi-static context like the tool catalogue; OpenAI caches 1024+ token prefixes).
_MAX_PREFIX_LENGTH = 8192


def is_responses_api_eligible(model: str) -> bool:
    """Return True if ``model`` supports the OpenAI Responses API.

    GPT-4.1+, GPT-5.x, GPT-6 and o-series are eligible; legacy models (gpt-4o,
    gpt-4-turbo, gpt-3.5) are not.

    Args:
        model: Model identifier.

    Returns:
        True if the model supports the Responses API.
    """
    return bool(_RESPONSES_API_PATTERN.match(model))


def _extract_static_prefix(content: str) -> str:
    """Extract the static (cacheable) prefix of a prompt, before the dynamic marker.

    Everything before the SINGLE canonical ``DYNAMIC_CONTEXT_MARKER`` is treated
    as static and cacheable. The marker is the one convention shared with the
    Anthropic ``cache_control`` split in ``anthropic_payload.py`` — provider adapters must
    agree on where "static" ends, or the same prompt caches differently per
    provider. Legacy alternative markers (``## DYNAMIC CONTEXT``,
    ``<TemporalContext>``, …) were dropped: matching them cut the prefix at mere
    literal MENTIONS of those tags inside static instructions.

    Args:
        content: Full system-message content.

    Returns:
        The static prefix (trimmed, capped at ``_MAX_PREFIX_LENGTH``).
    """
    marker_pos = content.find(DYNAMIC_CONTEXT_MARKER)
    static_prefix = content[:marker_pos].strip() if marker_pos != -1 else content.strip()
    if len(static_prefix) > _MAX_PREFIX_LENGTH:
        static_prefix = static_prefix[:_MAX_PREFIX_LENGTH]
    return static_prefix


def compute_prompt_cache_key(messages: list[BaseMessage], model: str) -> str:
    """Compute a stable ``prompt_cache_key`` from the static system-prompt prefix.

    OpenAI prefix-caches the first 1024+ identical tokens; routing requests of the
    same prompt type to the same ``prompt_cache_key`` improves the hit rate. Only
    the static portion of system messages is hashed (dynamic/user content is left
    to automatic prefix matching), so the key is stable across turns.

    The static part ends at the FIRST marker: a system message after the one
    holding it carries the turn's data (a ReAct turn's context blocks, a
    response's agent results) and is dynamic like the rest. Hashed whole, it
    gave every turn its own key -- and from GPT-5.6 on its own cache: measured
    on gpt-6-luna, a call sharing the previous one's static prefix read 0
    tokens under a new key and 2,831 under the same one (ADR-306).

    Args:
        messages: The messages about to be sent.
        model: Model id (fallback grouping when there is no system message).

    Returns:
        A 32-char SHA256 hex digest used as the OpenAI ``prompt_cache_key``.
    """
    static_parts: list[str] = []
    for msg in messages:
        if not isinstance(msg, SystemMessage):
            continue
        content = str(msg.content)
        static_parts.append(f"system:{_extract_static_prefix(content)}")
        if DYNAMIC_CONTEXT_MARKER in content:
            break
    if not static_parts:
        static_parts.append(f"model:{model}")

    combined = "|".join(static_parts)
    cache_key = hashlib.sha256(combined.encode()).hexdigest()[:32]
    logger.debug(
        "cache_key_generated",
        cache_key=cache_key[:12] + "...",
        static_parts_count=len(static_parts),
        static_prefix_length=len(combined),
    )
    return cache_key


class ChatOpenAICached(ChatOpenAI):
    """``ChatOpenAI`` that routes and marks the static prefix for the prompt cache.

    Thin subclass: it only overrides payload building, to add a computed
    ``prompt_cache_key`` when the caller did not already supply one and to place
    the static-prefix breakpoint on the models that accept it
    (:func:`~src.infrastructure.llm.providers.openai_payload.shape_openai_payload`).
    All other behaviour (Responses API, tools and their ``strict: false``,
    structured output, reasoning summaries, usage metadata, streaming) is the
    stock ``ChatOpenAI`` implementation.

    This is the ONLY custom OpenAI code remaining after the ResponsesLLM removal.
    """

    def _get_request_payload(
        self,
        input_: Any,
        *,
        stop: list[str] | None = None,
        **kwargs: Any,
    ) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        # Only inject when not explicitly provided by the caller (per-invocation
        # prompt_cache_key always wins). Guarded so a payload-shape change upstream
        # can never break the LLM call.
        try:
            if "prompt_cache_key" not in payload:
                messages = self._convert_input(input_).to_messages()
                payload["prompt_cache_key"] = compute_prompt_cache_key(messages, self.model_name)
        except Exception as exc:  # pragma: no cover - defensive: never break the call
            logger.debug(
                "prompt_cache_key_injection_skipped",
                error=str(exc),
                error_type=type(exc).__name__,
            )
        # From GPT-5.6 on the cache is written at breakpoints and billed 1.25x:
        # the static prefix gets one, or every call rewrites its whole prompt.
        return shape_openai_payload(payload, self.model_name)


def create_responses_llm(
    model: str,
    api_key: str,
    *,
    temperature: float = 0.7,
    max_tokens: int | None = None,
    top_p: float = 1.0,
    streaming: bool = False,
    reasoning_effort: str | None = None,
    organization: str | None = None,
    base_url: str | None = None,
    timeout: float | None = None,
    stream_chunk_timeout: float | None = None,
    require_finish_signal: bool | None = None,
) -> ChatOpenAICached:
    """Build a native ``ChatOpenAI`` (Responses API) with LIA cache-key routing.

    Args:
        model: OpenAI model id (gpt-4.1+, gpt-5.x, o-series).
        api_key: OpenAI API key.
        temperature: Sampling temperature (ignored by the API for reasoning models).
        max_tokens: Max output tokens (mapped to ``max_completion_tokens``).
        top_p: Nucleus sampling.
        streaming: Enable streaming.
        reasoning_effort: Reasoning effort for reasoning models (minimal/low/...).
            When set, the reasoning summary is requested: the reply carries it,
            and the administrator's debug panel shows it.
        organization: OpenAI organization id (optional).
        timeout: Per-attempt transport timeout in seconds (ADR-221) — the
            admin-visible per-slot value. None keeps the SDK default.
        stream_chunk_timeout: What an operator wrote for the slot's silent stream, if
            anything: the factory otherwise sets the slot's own timeout (ADR-221).
        require_finish_signal: What an operator wrote for the slot's end signal, if
            anything: the factory otherwise requires it of this family (ADR-221).

    Returns:
        Configured :class:`ChatOpenAICached`.
    """
    kwargs: dict[str, Any] = {
        "model": model,
        "api_key": api_key,
        "use_responses_api": True,
        "output_version": "responses/v1",
        "streaming": streaming,
    }
    if organization:
        kwargs["organization"] = organization
    if timeout is not None:
        kwargs["timeout"] = timeout
    if stream_chunk_timeout is not None:
        kwargs["stream_chunk_timeout"] = stream_chunk_timeout
    if require_finish_signal is not None:
        kwargs["require_finish_signal"] = require_finish_signal
    if base_url:
        # Hermetic qualification override (ADR-215): equals the SDK default
        # in normal operation, points at the fake provider in disposable runs.
        kwargs["base_url"] = base_url
    if max_tokens:
        kwargs["max_tokens"] = max_tokens

    if reasoning_effort:
        # Reasoning model: the API ignores sampling params; the reasoning summary is
        # requested, which the debug panel reads from the reply.
        kwargs["reasoning"] = {"effort": reasoning_effort, "summary": "auto"}
    elif is_reasoning_model(model):
        # A reasoning model with no effort asked for. Keying on the EFFORT
        # alone sent sampling parameters here, because the translator renders
        # nothing at `provider_default` — and this branch is the one that
        # actually runs: `_create_with_dedicated_client` is consulted before
        # the named "reasoning model parameter filter" in
        # `providers/adapter.py`, which no real OpenAI model ever reaches.
        #
        # Measured against the real API on `gpt-5.6-luna` (2026-09-06):
        # `top_p=0.9` answers 400 *Unsupported parameter*, `top_p=1.0` is
        # tolerated. Nothing broke only because every configured slot happens
        # to carry the neutral default; one administrator setting 0.9 would
        # have taken the slot down on every call.
        logger.debug(
            "responses_llm_sampling_omitted",
            model=model,
            msg="reasoning model with no effort asked: temperature and top_p omitted",
        )
    else:
        # Standard model: sampling params apply.
        kwargs["temperature"] = temperature
        kwargs["top_p"] = top_p

    logger.info(
        "creating_openai_responses_llm",
        model=model,
        streaming=streaming,
        reasoning_effort=reasoning_effort,
        msg="Using native ChatOpenAI (Responses API) with static-prefix cache key",
    )
    return ChatOpenAICached(**kwargs)
