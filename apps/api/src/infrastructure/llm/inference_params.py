"""What was actually SENT to a model, in one vocabulary (ADR-263, lot 7).

Article 12 asks for the parameters of the inference. LIA holds three different
answers to that, and only one of them is true:

1. ``llm_config_overrides`` — the CONFIGURATION. Mutable and unversioned:
   reading it tomorrow does not say what ran yesterday.
2. the ``LLMAgentConfig`` resolved in ``get_llm()`` — what LIA DECIDED. But
   ADR-245 coerces a reasoning level a model refuses, so the decided value is
   not always the sent one.
3. ``invocation_params``, which LangChain hands every callback — what was
   actually SENT.

This module reads the third. It needs no new plumbing: the tracking callback
already receives it beside the metadata it reads for ``llm_type`` (ADR-244).

Two rules, both established by probing the real adapters rather than the docs:

- **The output cap has four spellings** — ``max_completion_tokens`` (OpenAI),
  ``max_tokens`` (Anthropic), ``max_output_tokens`` (Google), ``num_predict``
  (Ollama, ADR-267) — and reasoning has four shapes (Ollama's ``think`` is a
  boolean or a level). Storing the provider's spelling would produce a register
  where one concept wears three names and compares with nothing.
- **An allowlist, never a dump.** No adapter leaks a credential in its
  invocation parameters today; nothing guarantees the next one will not, and a
  register is the last place a key should end up. The same rule the technical
  export already lives by.

Nothing here raises. It runs inside a LangChain callback, where an exception
would turn an observability concern into a broken turn.
"""

from __future__ import annotations

from typing import Any, Final, NamedTuple

from src.domains.agents.effects.chain_digest import row_digest

#: Every parameter worth keeping, and nothing else. A key absent from this set
#: never reaches a column, a digest or a log — which is what makes a future
#: adapter publishing ``api_key`` a non-event.
#:
#: ``_type`` is in: it is how the client names its own family, and losing it
#: would leave a row that cannot say which client answered.
INFERENCE_PARAM_ALLOWLIST: Final[frozenset[str]] = frozenset(
    {
        "_type",
        "model",
        "model_name",
        "temperature",
        "top_p",
        "top_k",
        "max_tokens",
        "max_completion_tokens",
        "max_output_tokens",
        "num_predict",
        "num_ctx",
        "frequency_penalty",
        "presence_penalty",
        "stop",
        "streaming",
        "stream",
        "n",
        # The three reasoning shapes, kept so the digest covers them even when
        # the readable columns cannot express a provider's oddity.
        "reasoning_effort",
        "reasoning",
        "thinking",
        # Claude's effort: ``ChatAnthropic`` publishes it here and nowhere else.
        "output_config",
        "thinking_level",
        "thinking_budget",
        "include_thoughts",
        "verbosity",
    }
)

#: What a client sends MERGED, the model's own first and the call's over it, while
#: LangChain publishes the call's alone. Claude's client does it for ``output_config``:
#: a native JSON request binds its ``format`` there, and the effort the model was built
#: with left the published parameters of every structured call (measured on
#: langchain-anthropic 1.5.6, 2026-12-22). Any other parameter of a call REPLACES the
#: model's, and what is published is what is sent.
_MERGED_AT_REQUEST: Final[tuple[str, ...]] = ("output_config",)

#: The three spellings of one concept, in the order a reader would look.
_OUTPUT_CAP_KEYS: Final[tuple[str, ...]] = (
    "max_output_tokens",
    "max_completion_tokens",
    "max_tokens",
    "num_predict",
)

#: What a client calls itself -> what LIA calls it. An unknown family is kept
#: AS DECLARED rather than mapped to None: a register that silently forgets
#: which client answered is worse than one carrying an un-normalised name.
_FAMILY_NAMES: Final[dict[str, str]] = {
    "openai-chat": "openai",
    "azure-openai-chat": "openai",
    "anthropic-chat": "anthropic",
    "chat-google-generative-ai": "google",
    "chat-vertexai": "google",
    "ollama-chat": "ollama",
    "chat-ollama": "ollama",
    "chat-deepseek": "deepseek",
}


class InferenceParams(NamedTuple):
    """The parameters of one call, normalised.

    Attributes:
        provider: The provider family that answered, as LIA names it: the one
            the factory configured when the model declares it, else the
            client's own family.
        temperature: As sent; None when the call did not set one.
        top_p: As sent.
        max_output_tokens: The output cap, whatever the provider calls it.
        reasoning_level: ADR-245's ladder vocabulary, never a provider spelling.
        reasoning_budget_tokens: The thinking budget, when one was set.
        params_digest: Over EVERY allowlisted parameter, so « was anything else
            set? » stays answerable when the readable columns cannot say.
    """

    provider: str | None
    temperature: float | None
    top_p: float | None
    max_output_tokens: int | None
    reasoning_level: str | None
    reasoning_budget_tokens: int | None
    params_digest: str


def capture_inference_params(
    params: dict[str, Any] | None,
    *,
    declared_provider: str | None = None,
    constructed: dict[str, Any] | None = None,
) -> InferenceParams:
    """Read one call's parameters into the register's vocabulary.

    Args:
        params: ``invocation_params`` as LangChain hands them to a callback,
            or None when a path does not provide them.
        declared_provider: The provider the factory configured for the model
            (its metadata). It wins over the client's class: Qwen answers
            through the OpenAI-compatible client, whose class says « openai ».
        constructed: The parameters the model was BUILT with, as LangChain
            serialises them for the same callback (``serialized["kwargs"]``).
            Read for what the client merges at the request alone
            (``_MERGED_AT_REQUEST``), through the same allowlist.

    Returns:
        The normalised record. Never raises.
    """
    kept = _sent(params, constructed)
    level, budget = _reasoning(kept)
    declared = declared_provider if isinstance(declared_provider, str) else None
    return InferenceParams(
        provider=declared or _provider(kept),
        temperature=_number(kept.get("temperature")),
        top_p=_number(kept.get("top_p")),
        max_output_tokens=_integer(_first_present(kept, _OUTPUT_CAP_KEYS)),
        reasoning_level=level,
        reasoning_budget_tokens=budget,
        params_digest=row_digest({key: _digestible(value) for key, value in kept.items()}),
    )


def requested_model(params: dict[str, Any] | None) -> str | None:
    """The model the request NAMED — what the slot is configured with.

    Not a column: the register keeps the model the provider REPORTED, which is
    what was billed. The two differ when a provider resolves an alias or
    answers under a dated snapshot, and a reader comparing a call with the
    configuration needs both (the debug panel).

    Args:
        params: ``invocation_params`` as LangChain hands them to a callback.

    Returns:
        The requested model, or None when the request named none readable.
    """
    kept = _allowlisted(params)
    for key in ("model", "model_name"):
        value = kept.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _sent(params: dict[str, Any] | None, constructed: object) -> dict[str, Any]:
    """The allowlisted parameters as the client SENT them.

    Args:
        params: The published parameters of the call.
        constructed: The parameters the model was built with, or anything else.

    Returns:
        The published parameters, with what the client merges at the request
        (the model's own first, the call's over it) put back together.
    """
    kept = _allowlisted(params)
    own = constructed if isinstance(constructed, dict) else {}
    for key in _MERGED_AT_REQUEST:
        built, called = own.get(key), kept.get(key)
        if isinstance(built, dict) and (called is None or isinstance(called, dict)):
            kept[key] = {**built, **(called or {})}
    return kept


def _allowlisted(params: dict[str, Any] | None) -> dict[str, Any]:
    """The allowlisted parameters, and nothing else (never a dump)."""
    return {key: value for key, value in (params or {}).items() if key in INFERENCE_PARAM_ALLOWLIST}


def _first_present(kept: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """The first of several spellings that carries a value.

    Args:
        kept: The allowlisted parameters.
        keys: The spellings, in reading order.

    Returns:
        The value, or None.
    """
    for key in keys:
        if kept.get(key) is not None:
            return kept[key]
    return None


def _provider(kept: dict[str, Any]) -> str | None:
    """Name the client family the way LIA names it.

    Args:
        kept: The allowlisted parameters.

    Returns:
        The family, or None when the client declared none.
    """
    declared = kept.get("_type")
    if not isinstance(declared, str) or not declared:
        return None
    return _FAMILY_NAMES.get(declared, declared)


def _reasoning(kept: dict[str, Any]) -> tuple[str | None, int | None]:
    """Read the reasoning ask in ADR-245's vocabulary, whatever the provider.

    Args:
        kept: The allowlisted parameters.

    Returns:
        ``(level, budget_tokens)``. A shape this does not recognise yields
        ``(None, None)`` rather than an exception: a provider changing its
        payload must degrade to « unknown », never to a failed turn.
    """
    level: object = kept.get("reasoning_effort") or kept.get("thinking_level")
    budget = _integer(kept.get("thinking_budget"))
    # In reading order: a spelling read earlier wins over a later one.
    for read in (_claude_reasoning, _reasoning_field):
        found_level, found_budget = read(kept)
        level = level or found_level
        budget = budget if budget is not None else found_budget
    return (str(level) if isinstance(level, str) and level else None), budget


def _claude_reasoning(kept: dict[str, Any]) -> tuple[object, int | None]:
    """Claude's shapes: a budget in ``thinking``, the depth in ``output_config``.

    ``ChatAnthropic`` publishes ``output_config`` and never its ``effort`` field,
    which is why the adapter carries the depth there (ADR-306); ``disabled`` is
    the off switch, spelled out since Opus 5 thinks unasked, and
    ``between_tools`` is Sonnet 5.5's (it refuses ``disabled``) -- both are the
    ladder's ``none``.

    Args:
        kept: The allowlisted parameters.

    Returns:
        ``(level, budget_tokens)``, each None when absent.
    """
    level: object = None
    budget: int | None = None
    thinking = kept.get("thinking")
    if isinstance(thinking, dict):
        budget = _integer(thinking.get("budget_tokens"))
        if thinking.get("type") in ("disabled", "between_tools"):
            level = "none"
    output_config = kept.get("output_config")
    if level is None and isinstance(output_config, dict):
        level = output_config.get("effort")
    return level, budget


def _reasoning_field(kept: dict[str, Any]) -> tuple[object, int | None]:
    """OpenAI's ``reasoning`` object, and Ollama's ``think`` (a boolean or a level).

    Args:
        kept: The allowlisted parameters.

    Returns:
        ``(level, budget_tokens)``, each None when absent. Ollama's ``True``
        (server default, depth unknown) deliberately says nothing rather than
        inventing a depth.
    """
    reasoning = kept.get("reasoning")
    if isinstance(reasoning, dict):
        return reasoning.get("effort"), _integer(reasoning.get("max_tokens"))
    if reasoning is False:
        # ``think=false``: thinking switched off, i.e. the ladder's ``none``.
        return "none", None
    if isinstance(reasoning, str):
        return reasoning, None
    return None, None


def _number(value: Any) -> float | None:
    """A float, or None — never a coerced zero.

    Args:
        value: The raw parameter.

    Returns:
        The value. ``0.0`` is kept: it is a meaningful temperature, and
        confusing it with « unset » would misreport a deterministic call.
    """
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _integer(value: Any) -> int | None:
    """An int, or None.

    Args:
        value: The raw parameter.

    Returns:
        The value.
    """
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else None


def _digestible(value: Any) -> Any:
    """Render a value the canonical encoding can take.

    The encoding deliberately refuses any type nobody pinned — a rule this
    module respects rather than relaxes, because the same encoding seals the
    tamper-evident chain and its vectors are frozen. So the rendering happens
    HERE, on the caller's side, and only for the two shapes the encoding has no
    opinion about:

    - a **float** becomes ``repr()``: the shortest text that round-trips to the
      same IEEE-754 double, so ``0.3`` digests identically on every machine;
    - a **nested payload** (a provider's reasoning block, a stop list) becomes a
      sorted, bracketed text. It must MOVE the digest — that is the whole point
      of digesting more than the readable columns — and refusing it would leave
      a parameter nobody can detect a change in.

    Args:
        value: The raw parameter.

    Returns:
        A scalar the canonical encoding accepts.
    """
    if isinstance(value, float):
        return repr(value)
    if value is None or isinstance(value, str | bool | int):
        return value
    if isinstance(value, dict):
        return "{" + ",".join(f"{k}={_digestible(value[k])}" for k in sorted(map(str, value))) + "}"
    if isinstance(value, list | tuple):
        return "[" + ",".join(str(_digestible(item)) for item in value) + "]"
    return repr(value)


__all__ = ["INFERENCE_PARAM_ALLOWLIST", "InferenceParams", "capture_inference_params"]
