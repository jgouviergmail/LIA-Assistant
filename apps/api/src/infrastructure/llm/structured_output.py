"""
Generic Structured Output Helper with Multi-Provider Support.

Provides a unified interface for obtaining structured (Pydantic) outputs from LLMs,
automatically handling provider-specific capabilities:
- Native structured output via .with_structured_output()
- JSON asked for in the prompt, where no native form carries the request
- Strict mode for OpenAI (json_schema with strict=True) for compatible schemas

A door sends ONE request (ADR-221) and hands what came back to ``structured_output_results``,
which reads, repairs or refuses it in the same order whichever door asked.

This abstraction ensures that all nodes (router, planner, etc.) can work seamlessly
with any LLM provider without knowing the underlying implementation details.

Architecture (LangChain v1.1 / LangGraph v1.0 Best Practices):
- Generic, reusable helper for all agents
- Provider-agnostic interface
- Explicit capability checking (no runtime provider detection)
- Conditional strict mode for 100% schema conformance (OpenAI only)
- Proper error handling and fallback mechanisms
- Type-safe with Pydantic models

Strict Mode (OpenAI only):
    When a schema is strict-compatible AND provider is OpenAI, uses:
    - method="json_schema" with strict=True
    - Guarantees 100% schema conformance
    - Incompatible schemas fallback to method="function_calling"

    Strict-incompatible patterns:
    - dict[str, Any] (additionalProperties)
    - >100 properties
    - >5 nesting levels
    - Open-ended unions

Usage:
    >>> from pydantic import BaseModel
    >>> class RouterDecision(BaseModel):
    ...     reasoning: str
    ...     next_node: str
    >>>
    >>> llm = get_llm("planner")
    >>> result = get_structured_output(
    ...     llm=llm,
    ...     prompt="Route this message...",
    ...     schema=RouterDecision,
    ...     provider="ollama"
    ... )
    >>> print(result.next_node)  # Pydantic model instance
"""

import json
from typing import Any
from uuid import UUID

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, ValidationError

from src.core.claude_surface import claude_surface, requests_thinking
from src.core.config import settings
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.infrastructure.llm.client_retries import may_be_asked_again
from src.infrastructure.llm.invoke_helpers import (
    enrich_config_with_node_metadata,
    langgraph_node_from_config,
)

# Which native request a schema takes lives in its own module; re-exported here.
from src.infrastructure.llm.native_form import (  # noqa: F401  (re-export)
    native_form,
    native_structured_method,
    resolve_strict_mode,
)
from src.infrastructure.llm.output_schema import request_form, require_fixed_shape
from src.infrastructure.llm.reasoning.profiles import is_deepseek_thinking_model

# Strict-mode schema analysis lives in its own module; re-exported here so
# callers keep a single import surface.
from src.infrastructure.llm.strict_schema import (  # noqa: F401  (re-export)
    _analyze_schema_strict_compatibility,
    _count_total_properties,
    _get_max_nesting_depth,
    _has_type_indicator,
    _schema_has_additional_properties,
)

# The error taxonomy lives in its own module (file-size ratchet); re-exported
# here so every caller keeps one import surface.
from src.infrastructure.llm.structured_output_errors import (  # noqa: F401  (re-export)
    StructuredOutputCallError,
    StructuredOutputDeclinedError,
    StructuredOutputError,
    StructuredOutputRefusedError,
    StructuredOutputTruncatedError,
    call_failure,
    raise_if_provider_refused,
)
from src.infrastructure.llm.structured_output_forms import DoorRequest, native_or_tolerant
from src.infrastructure.llm.structured_output_results import (
    count_outcome as _count_outcome,
)
from src.infrastructure.llm.structured_output_results import (
    read_call,
    read_json,
    refuse_if_stopped_in_call,
    rejected_output,
    settle_answer,
    settle_native_result,
)
from src.infrastructure.llm.tool_call_rescue import refusal_verdict
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


def _llm_model_id(llm: BaseChatModel) -> str:
    """Best-effort model identifier, for the form declared for it and the log lines."""
    model = getattr(llm, "model_name", None) or getattr(llm, "model", None)
    return str(model) if model else "unknown"


def _in_one_piece(llm: BaseChatModel) -> BaseChatModel:
    """The client, kept from streaming by itself: nobody watches a structure being written."""
    if getattr(llm, "streaming", None) is not True:
        return llm
    return llm.model_copy(update={"streaming": False})


def _is_v4_thinking_enabled(llm: BaseChatModel) -> bool:
    """Detect whether ``llm`` is a DeepSeek thinking-family instance with thinking ON.

    The family (``deepseek-flash`` and the ``deepseek-v4-*`` aliases) is
    recognised through the ONE declaration in ``reasoning/profiles.py``; the
    ``extra_body`` attribute populated by ``_create_deepseek_llm`` says whether
    thinking was switched off. Used to route around the ``tool_choice``
    restriction in ``get_structured_output``.

    Returns False (safe default) for any non-DeepSeek instance, any V3
    model, or any family instance with ``reasoning_effort=none`` (thinking
    explicitly disabled by the admin).
    """
    model_name = getattr(llm, "model_name", "") or ""
    if not is_deepseek_thinking_model(model_name):
        return False

    extra_body = getattr(llm, "extra_body", None) or {}
    thinking_cfg = extra_body.get("thinking") if isinstance(extra_body, dict) else None
    if not isinstance(thinking_cfg, dict):
        # No explicit thinking config: V4 default is enabled.
        return True
    return thinking_cfg.get("type") == "enabled"


async def get_structured_output[T: BaseModel](
    llm: BaseChatModel,
    messages: list[BaseMessage] | ChatPromptTemplate,
    schema: type[T],
    provider: str,
    node_name: str | None = None,
    config: RunnableConfig | None = None,
    user_id: str | UUID | None = None,
    **invoke_kwargs: Any,
) -> T:
    """
    Get structured output from LLM with automatic provider-specific handling.

    This is the main entry point for obtaining Pydantic-typed responses from any LLM.
    It automatically selects the optimal approach based on provider capabilities:

    - **Native Structured Output**:
      Uses `.with_structured_output()` which directly parses Pydantic schemas
      via the provider's native API (e.g., OpenAI's /v1/chat/completions/parse)

    - **JSON Mode Fallback** (a provider or a request no native form serves):
      Augments the prompt with JSON schema instructions, then parses the text of the answer

    **Phase 2.1 - Token Tracking Alignment**:
    This function automatically enriches the config with node metadata to ensure
    callbacks receive the correct node_name for token tracking metrics.

    Args:
        llm: LangChain BaseChatModel instance (from get_llm factory)
        messages: Either a list of BaseMessage objects or a ChatPromptTemplate.
            If ChatPromptTemplate, it will be invoked to generate messages.
        schema: Pydantic BaseModel class defining the expected output structure
        provider: Provider name ("openai", "anthropic", "deepseek", "ollama", "perplexity")
        node_name: Optional node identifier for metrics. If None, extracted from config.
        config: Optional RunnableConfig (will be enriched with node_name metadata)
        **invoke_kwargs: Additional keyword arguments passed to llm.invoke()
            (e.g., temperature override, max_tokens override, etc.)

    Returns:
        T: Instance of the Pydantic schema with validated data

    Raises:
        StructuredOutputError: If the call fails, or its answer is cut, declined or unusable

    Examples:
        >>> # Example 1: Native structured output (OpenAI) with node_name
        >>> from pydantic import BaseModel
        >>> class Decision(BaseModel):
        ...     reasoning: str
        ...     action: str
        >>>
        >>> llm = get_llm("planner")
        >>> messages = [HumanMessage(content="What should I do?")]
        >>> result = get_structured_output(
        ...     llm=llm,
        ...     messages=messages,
        ...     schema=Decision,
        ...     provider="openai",
        ...     node_name="router",  # For token tracking
        ...     config=config
        ... )
        >>> print(result.action)  # "search"

        >>> # Example 2: Auto-detect node_name from config
        >>> result = get_structured_output(
        ...     llm=llm,
        ...     messages=messages,
        ...     schema=Decision,
        ...     provider="ollama",
        ...     config=config  # node_name extracted from config["metadata"]["langgraph_node"]
        ... )

        >>> # Example 3: Using ChatPromptTemplate
        >>> template = ChatPromptTemplate.from_messages([
        ...     ("system", "You are a helpful assistant"),
        ...     ("human", "{query}")
        ... ])
        >>> result = get_structured_output(
        ...     llm=llm,
        ...     messages=template.invoke({"query": "What's the weather?"}),
        ...     schema=Decision,
        ...     provider="anthropic",
        ...     node_name="response"
        ... )
    """
    # The innermost door to a paid model, and therefore where the ceilings are
    # asked (ADR-271): every euro here is spent on the DEPLOYMENT's provider
    # key, so the instance's daily bound applies to every call and the
    # per-account bound to the calls that have an owner. The retry wrapper
    # above used to be the only guarded entry, while nine modules called this
    # function directly. ``user_id`` when the caller knows it, ``config``
    # metadata otherwise.
    # A schema no census saw is held here first, before anything is asked or spent (LS-2).
    require_fixed_shape(schema)
    await enforce_usage_limit(user_id, layer="structured_output", config=config)

    schema_name = schema.__name__
    logger.debug(
        "structured_output_request",
        provider=provider,
        schema=schema_name,
        supports_native=settings.provider_supports_structured_output.get(provider, False),
    )

    # **Phase 2.1 - Token Tracking Alignment Fix**
    # Extract node_name from config if not provided explicitly
    if node_name is None:
        node_name = langgraph_node_from_config(config) or "unknown"

    # Enrich config to ensure callbacks receive node_name.
    # This is CRITICAL for token tracking - without it, all metrics show node_name="unknown".
    enriched_config = enrich_config_with_node_metadata(config, node_name)
    llm = _in_one_piece(llm)

    # Merge enriched config into invoke_kwargs
    # This ensures the config is passed to ALL downstream LLM calls
    invoke_kwargs["config"] = enriched_config

    logger.debug(
        "structured_output_config_enriched",
        node_name=node_name,
        node_name_source="explicit" if node_name else "config_metadata",
    )

    # Convert ChatPromptTemplate to messages if needed
    if isinstance(messages, ChatPromptTemplate):
        # Assume template has already been invoked with variables
        # If not, this will raise a clear error
        final_messages = messages.messages
    else:
        final_messages = messages

    # Check provider capabilities
    supports_native = settings.provider_supports_structured_output.get(provider, False)

    # DeepSeek V4 with thinking enabled rejects forced ``tool_choice`` (the
    # mechanism used by LangChain's ``with_structured_output(method="function_calling")``).
    # The DeepSeek API surfaces this as ``400 - 'deepseek-reasoner does not support
    # this tool_choice'`` even when the request targets ``deepseek-v4-flash`` /
    # ``deepseek-v4-pro``, because thinking-mode requests are routed to a
    # reasoner-style backend internally. JSON mode (``response_format={"type":
    # "json_object"}``) does not use ``tool_choice`` and is accepted, so we
    # downgrade to the JSON-mode fallback path for this specific combination.
    # When thinking is OFF (``reasoning_effort=none``), V4 behaves like V3
    # ``deepseek-chat`` and the native ``function_calling`` path works.
    if supports_native and provider == "deepseek" and _is_v4_thinking_enabled(llm):
        logger.info(
            "deepseek_v4_thinking_structured_output_json_fallback",
            provider=provider,
            schema=schema_name,
            msg="DeepSeek V4 with thinking ON rejects forced tool_choice — "
            "downgrading to JSON-mode fallback for structured output",
        )
        supports_native = False

    try:
        if supports_native:
            # Path 1: Native structured output (invoke_kwargs now carry the enriched config);
            # a refused request SHAPE is sent once in the provider's tolerant form.
            return await native_or_tolerant(
                _get_native_structured_output,
                _get_json_mode_fallback,
                DoorRequest(llm, final_messages, schema, provider, invoke_kwargs),
                model=_llm_model_id(llm),
            )
        else:
            # Path 2: JSON mode fallback
            return await _get_json_mode_fallback(
                llm=llm,
                messages=final_messages,
                schema=schema,
                provider=provider,
                **invoke_kwargs,  # Now includes enriched config
            )

    except Exception as e:
        logger.error(
            "structured_output_failed",
            provider=provider,
            schema=schema_name,
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )
        raise


def _anthropic_needs_auto_tool(llm: BaseChatModel) -> bool:
    """Whether the tool path needs auto choice to retain the configured thinking.

    Manual thinking rejects a forced tool; adaptive thinking on accepting
    generations skips thinking when forced (and LangChain drops the forced
    choice). Other generations refuse forcing outright. When native JSON is
    unavailable, auto choice preserves these constraints but guarantees no call.
    """
    if requests_thinking(getattr(llm, "thinking", None)):
        return True
    return not claude_surface(_llm_model_id(llm)).accepts_forced_tool_choice


async def _structured_via_auto_tool[T: BaseModel](
    llm: BaseChatModel,
    messages: list[BaseMessage],
    schema: type[T],
    provider: str = "unknown",
    **invoke_kwargs: Any,
) -> T:
    """Structured output via ``tool_choice="auto"`` instead of a forced tool.

    Claude outside native JSON: a forced tool would drop the configured thinking, or
    the generation refuses forcing outright (``_anthropic_needs_auto_tool``). Auto
    choice is accepted but guarantees no call, and no other request shape keeps the
    contract: this door is the last one. A provider refusal is final, a failed call
    is raised as itself, and a reply with no usable call is refused with its observed
    validation reason.

    A short directive asks the model to call the tool. The answer is settled as on
    every door (``settle_answer``): read, repaired or refused, and counted.

    Args:
        llm: The chat model.
        messages: The structured-output prompt messages.
        schema: Target Pydantic schema.
        provider: Provider name, for the outcome counted and the refusals.
        **invoke_kwargs: Carries ``config`` for token tracking / tracing.

    Returns:
        A validated ``schema`` instance.

    Raises:
        StructuredOutputTruncatedError: When the provider reports the answer
            cut at its output budget (ADR-275).
        StructuredOutputError: When it declined the answer, or wrote no usable call.
        StructuredOutputRefusedError: On a deterministic provider refusal: the
            unchanged request meets the same end.
        StructuredOutputCallError: When the call itself raised (a provider or
            transport failure), chained to what it raised.
    """
    schema_name = schema.__name__
    # NOTE (prompt impact): unlike the forced-tool path (``with_structured_output``,
    # which adds nothing to the prompt), ``tool_choice="auto"`` needs an explicit
    # nudge so the model reliably calls the tool. This prepends ONE extra
    # SystemMessage to the effective prompt — a deliberate, minor change to the
    # input of structured nodes (e.g. query_analyzer, planner). If a classification
    # drift is ever observed on the auto-tool path, this directive is the first
    # thing to revisit (wording/placement), not the schema itself.
    directive = SystemMessage(
        content=(
            f"Respond by calling the `{schema_name}` tool with your complete "
            "structured analysis. Reason about the input first, then call it."
        )
    )
    bound = llm.bind_tools([request_form(schema, compiled=False)], tool_choice="auto")
    try:
        ai_msg = await bound.ainvoke([directive, *messages], **invoke_kwargs)
    except Exception as exc:  # said as itself, never as « nothing usable »
        logger.warning(
            "structured_auto_tool_failed",
            schema=schema_name,
            error=str(exc),
            error_type=type(exc).__name__,
        )
        # No other door follows: the call's own failure is the answer. Returned as
        # « nothing usable », a 503 read as « produced no valid tool call », lost its
        # cause and was counted the model's rejection (2026-10-22).
        failure = call_failure(exc, provider, schema_name, "Auto-tool structured output")
        _count_outcome(provider, schema_name, "call_failed")
        raise failure from exc

    whole, parsing_error = read_call(ai_msg, schema)
    answer = settle_answer(ai_msg, whole, schema, provider)
    if answer is not None:
        return answer
    logger.warning(
        "structured_auto_tool_parse_failed",
        provider=provider,
        model=_llm_model_id(llm),
        schema=schema_name,
        reason=refusal_verdict(ai_msg, parsing_error),
    )
    raise rejected_output(ai_msg, parsing_error, provider, schema_name)


async def _get_native_structured_output[T: BaseModel](
    llm: BaseChatModel,
    messages: list[BaseMessage],
    schema: type[T],
    provider: str,
    allow_constrained: bool = True,
    **invoke_kwargs: Any,
) -> T:
    """
    Get structured output using provider's native Pydantic support.

    ``allow_constrained=False`` keeps the request off the forms the provider compiles into a
    grammar (Claude's native JSON, OpenAI's strict schema): the tolerant form a refused shape
    is sent in once (``structured_output_forms``).

    Uses LangChain's .with_structured_output() which leverages:
    - OpenAI: json_schema with strict=True (100% conformance) OR function_calling (flexible)
    - Anthropic: Native JSON for admitted schemas, otherwise tool-based output
    - Ollama: json_schema, its native ``format``
    - Everyone else: function_calling

    The answer comes with its raw message (``include_raw``), whichever way it came: what the
    provider said of it is read there, and a text written instead of the forced call too
    (prompt conflict — audit D5).

    **Strict Mode (OpenAI only)**:
    When schema is strict-compatible (no dict[str, Any], <100 props, <5 nesting),
    uses method="json_schema" with strict=True for guaranteed conformance.
    Otherwise falls back to method="function_calling".

    Args:
        llm: LangChain BaseChatModel instance
        messages: List of messages for the conversation
        schema: Pydantic BaseModel class
        provider: Provider name (for logging)
        **invoke_kwargs: Additional invocation parameters

    Returns:
        T: Validated Pydantic model instance

    Raises:
        StructuredOutputError: If the call fails, or its answer is cut, declined or unusable
    """
    schema_name = schema.__name__

    # JSON output enforces an answer without forcing a tool (which can skip
    # adaptive thinking). Dynamic/unsupported schemas retain their tool path.
    form = native_form(_llm_model_id(llm), schema, provider, allow_constrained=allow_constrained)
    anthropic_json = form.anthropic_json
    if anthropic_json:
        messages = [SystemMessage(load_prompt("structured_output_json_directive")), *messages]

    # Auto-tool path (tool_choice="auto" instead of a forced tool): Claude schemas
    # outside native JSON, to keep the configured thinking or to avoid a forced tool
    # the generation refuses. A miss is final, never a second generation.
    if provider == "anthropic" and not anthropic_json and _anthropic_needs_auto_tool(llm):
        answer = await _structured_via_auto_tool(
            llm=llm, messages=messages, schema=schema, provider=provider, **invoke_kwargs
        )
        logger.info("structured_auto_tool_success", provider=provider, schema=schema_name)
        return answer

    # Strict mode compatibility (OpenAI only), decided with the form above.
    use_strict_mode = form.use_strict_mode

    logger.debug(
        "using_native_structured_output",
        provider=provider,
        schema=schema_name,
        strict_compatible=form.strict_compatible,
        strict_reason=form.strict_reason,
        use_strict_mode=use_strict_mode,
        capability_provenance=form.provenance,
    )

    try:
        # Create structured LLM wrapper with conditional strict mode
        #
        # P0 Migration - Strict Mode Conditionnel (Chantier 4):
        # - OpenAI with strict-compatible schema: method="json_schema", strict=True
        #   → Guarantees 100% schema conformance
        #   → Rejects additionalProperties, >100 props, >5 nesting
        #
        # - OpenAI with incompatible schema: method="function_calling"
        #   → More permissive, supports dict[str, Any]
        #   → Used for ExecutionStep.parameters and similar
        #
        # - Anthropic: method="json_schema" for admitted schemas; otherwise tools
        # - DeepSeek: method="function_calling"
        #
        # See: https://platform.openai.com/docs/guides/structured-outputs#supported-schemas
        if use_strict_mode:
            logger.info(
                "strict_mode_enabled",
                provider=provider,
                schema=schema_name,
            )
        elif provider == "openai" and not form.strict_compatible:
            logger.debug(
                "strict_mode_fallback",
                provider=provider,
                schema=schema_name,
                reason=form.strict_reason,
            )

        # A json_schema request is compiled into a grammar; a function call is only declared.
        structured_llm = llm.with_structured_output(
            form.request(schema, provider), include_raw=True, **form.method_kwargs(provider)
        )
        bundle = await structured_llm.ainvoke(messages, **invoke_kwargs)
        result = settle_native_result(
            bundle, schema, provider, json_output=form.answered_in_text(provider)
        )
        logger.info(
            "native_structured_output_success",
            provider=provider,
            schema=schema_name,
            strict_mode=use_strict_mode,
        )
        return result

    except StructuredOutputError:
        # Already fully qualified (e.g. rescue failure with raw_output attached)
        # — do not re-wrap, it would drop the diagnostic payload.
        raise

    except ValidationError as e:
        # The SDK's own parse inside the call (OpenAI strict) may have met a stopped answer.
        refuse_if_stopped_in_call(e, provider, schema_name)
        # Pydantic validation failed (LLM output didn't match schema)
        _count_outcome(provider, schema_name, "rejected")
        raise StructuredOutputError(
            f"Pydantic validation failed for {schema_name}: {e}",
            provider=provider,
            schema_name=schema_name,
            original_error=e,
        ) from e

    except Exception as e:
        refuse_if_stopped_in_call(e, provider, schema_name)
        # The model call itself failed: a provider or transport error, said as itself.
        failure = call_failure(
            e,
            provider,
            schema_name,
            "Native structured output",
            constrained=form.constrained,
        )
        _count_outcome(provider, schema_name, "call_failed")
        raise failure from e


async def _get_json_mode_fallback[T: BaseModel](
    llm: BaseChatModel,
    messages: list[BaseMessage],
    schema: type[T],
    provider: str,
    **invoke_kwargs: Any,
) -> T:
    """
    Get structured output as a text the prompt asks to be JSON, where no native form serves.

    The schema and its instructions travel in one more system message. The answer is read,
    repaired and counted as on every other door (``structured_output_results``).

    No ``response_format`` is bound, on purpose: LangChain's ChatOpenAI then calls
    ``/v1/chat/completions/parse``, which a provider with a basic OpenAI compatibility
    does not serve. The instructions alone ask for JSON, and work everywhere.

    Args:
        llm: LangChain BaseChatModel instance
        messages: List of messages for the conversation
        schema: Pydantic BaseModel class
        provider: Provider name (for logging)
        **invoke_kwargs: Additional invocation parameters

    Returns:
        T: Validated Pydantic model instance

    Raises:
        StructuredOutputError: If the call fails, or its answer is cut, declined or unusable
    """
    schema_name = schema.__name__
    logger.debug("using_json_mode_fallback", provider=provider, schema=schema_name)
    augmented_messages = _augment_messages_with_json_instructions(
        messages=messages,
        schema_name=schema_name,
        json_schema=schema.model_json_schema(),
    )
    try:
        response = await llm.ainvoke(augmented_messages, **invoke_kwargs)
        whole, unread = read_json(response, schema)
        result = settle_answer(response, whole, schema, provider)
        if result is None:
            raise rejected_output(response, unread, provider, schema_name)
        logger.info("json_mode_fallback_success", provider=provider, schema=schema_name)
        return result
    except StructuredOutputError:
        raise
    except Exception as e:
        # The model call itself failed: a provider or transport error, said as itself.
        failure = call_failure(e, provider, schema_name, "JSON mode fallback")
        _count_outcome(provider, schema_name, "call_failed")
        raise failure from e


def _augment_messages_with_json_instructions(
    messages: list[BaseMessage],
    schema_name: str,
    json_schema: dict[str, Any],
) -> list[BaseMessage]:
    """
    Augment conversation messages with JSON output instructions.

    Adds a system message with:
    - Clear instructions to output ONLY valid JSON
    - The JSON schema definition
    - Examples of correct formatting

    This ensures the LLM understands it must produce structured JSON output
    even when using providers that don't have native structured output support.

    Args:
        messages: Original conversation messages
        schema_name: Name of the Pydantic schema (for reference)
        json_schema: JSON schema dict (from Pydantic model_json_schema())

    Returns:
        list[BaseMessage]: Augmented messages with JSON instructions prepended
    """
    # Format JSON schema for readability
    schema_str = json.dumps(json_schema, indent=2)

    # Create instruction message
    instruction = f"""You MUST respond with ONLY valid JSON that matches this schema:

Schema name: {schema_name}

```json
{schema_str}
```

CRITICAL RULES:
1. Output ONLY valid JSON - no markdown, no explanations, no additional text
2. Follow the schema exactly - all required fields must be present
3. Use correct data types (strings, numbers, booleans, arrays, objects)
4. Do not include comments in the JSON

Example of CORRECT output:
{{"field1": "value1", "field2": 123, "field3": true}}

Example of INCORRECT output (DO NOT DO THIS):
Here is the JSON: {{"field1": "value1"}}
```json
{{"field1": "value1"}}
```

Begin your response now with ONLY the JSON object:"""

    # Create system message with instructions
    json_instruction_msg = SystemMessage(content=instruction)

    # Prepend instruction to existing messages
    # This ensures the instruction is the first thing the LLM sees
    return [json_instruction_msg] + messages


# ============================================================================
# Convenience Functions for Common Use Cases
# ============================================================================


async def get_structured_output_with_retry[T: BaseModel](
    llm: BaseChatModel,
    messages: list[BaseMessage] | ChatPromptTemplate,
    schema: type[T],
    provider: str,
    node_name: str | None = None,
    config: RunnableConfig | None = None,
    max_retries: int = 3,
    user_id: str | UUID | None = None,
    **invoke_kwargs: Any,
) -> T:
    """
    Get structured output with automatic retry on transient failures.

    Useful for production environments where LLM API calls may occasionally fail
    due to network issues, rate limits, or temporary service outages. A failed
    CALL is sent again here only when ``caller_may_relaunch`` says so: never on a
    client that owns its retries (the vendor SDK already spent the budget the
    relaunch policy gave it, zero included), and never once the request may have
    reached the provider — a timeout's generation may be running and billed (Q3).
    An unusable ANSWER is retried here whatever the client, unless its provider cut
    or declined it: the same request meets the same end (``may_be_asked_again``).

    Args:
        llm: LangChain BaseChatModel instance
        messages: Messages or template for the conversation
        schema: Pydantic BaseModel class
        provider: Provider name
        node_name: Optional node identifier for metrics
        config: Optional RunnableConfig (will be enriched with node_name metadata)
        max_retries: Maximum number of retry attempts (default: 3)
        user_id: Account this call belongs to, when the caller knows it. This
            door carried no usage check at all until 2026-09-07, so the
            debrief, the telephony synthesis and the self-diagnosis spent
            where no ceiling could refuse them.
        **invoke_kwargs: Additional invocation parameters

    Returns:
        T: Validated Pydantic model instance

    Raises:
        StructuredOutputError: If all retries fail
        UsageLimitExceededError: If the owning account is over its allowance
    """
    schema_name = schema.__name__
    last_error = None

    for attempt in range(1, max_retries + 1):
        try:
            return await get_structured_output(
                llm=llm,
                messages=messages,
                schema=schema,
                provider=provider,
                node_name=node_name,
                config=config,
                user_id=user_id,
                **invoke_kwargs,
            )
        except StructuredOutputError as e:
            if not may_be_asked_again(llm, e, attempt - 1):
                raise
            last_error = e
            if attempt == max_retries:
                # Final attempt failed
                logger.error(
                    "structured_output_all_retries_failed",
                    provider=provider,
                    schema=schema_name,
                    attempts=max_retries,
                )
                raise
            logger.warning(
                "structured_output_retry",
                attempt=attempt,
                max_retries=max_retries,
                provider=provider,
                schema=schema_name,
                error=str(e),
            )

    # Should never reach here, but type checker needs it
    if last_error:
        raise last_error
    raise StructuredOutputError(
        "Unexpected error in retry loop",
        provider=provider,
        schema_name=schema_name,
    )
