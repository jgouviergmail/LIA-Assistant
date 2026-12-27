"""
LLM Configuration Helper — Resolves effective LLM config for any agent type.

Resolution flow: LLM_DEFAULTS (code constants) → configured deployment defaults
→ DB override (in-memory cache) → the
output cap the catalogue vouches for the configured model
(``infrastructure/llm/output_cap.py``) → Effective config.

Usage:
    >>> from src.core.llm_config_helper import get_llm_config_for_agent
    >>> config = get_llm_config_for_agent(settings, "planner")
    >>> print(config.model)  # "gpt-4.1-nano" (from LLM_DEFAULTS)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from src.core.claude_surface import claude_surface
from src.core.constants import (
    CAPABILITY_PROVENANCE_DECLARED,
    LLM_RUN_BOUND_MARGIN_SECONDS,
    WRITING_ASSIST_SLOT,
)
from src.core.llm_agent_config import LLMAgentConfig
from src.core.reasoning_intent import ReasoningIntent, requested_level
from src.core.reasoning_profiles import resolve_reasoning_profile
from src.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:
    from src.core.config import Settings

logger = get_logger(__name__)

# Canonical name mapping: aliases → canonical llm_type in LLM_DEFAULTS/LLM_TYPES_REGISTRY.
# The domain's name (email_agent) maps to the slot's canonical name in LLM_DEFAULTS.
_ALIAS_MAP: dict[str, str] = {
    "email_agent": "emails_agent",
}


def _resolve_canonical_type(agent_type: str) -> str:
    """Resolve an agent type alias to its canonical name in LLM_DEFAULTS."""
    return _ALIAS_MAP.get(agent_type, agent_type)


def get_llm_config_for_agent(settings: Settings, agent_type: str) -> LLMAgentConfig:
    """
    Get effective LLM config for a specific agent type.

    Resolution: code → configured deployment defaults → DB override cache → the output
    cap the catalogue vouches for the configured model
    (``infrastructure/llm/output_cap.py``) → Effective config. Every reader of
    ``max_tokens`` therefore works with the capped budget the request carries
    (a provider branch may still lower it with a ceiling of its own).

    Args:
        settings: Application settings supplying deployment defaults.
        agent_type: Agent type identifier (e.g., "planner", "response")

    Returns:
        LLMAgentConfig instance with effective parameters

    Raises:
        ValueError: If agent_type is not recognized
    """
    effective = _merged_config(agent_type, settings=settings)
    canonical_type = _resolve_canonical_type(agent_type)

    # Report only, never reject: this model came from a code default or from an
    # admin decision, and the catalogue is evidence, not authority over a human
    # (ADR-244). The hard filter applies to policy candidates alone.
    from src.infrastructure.llm.capability_gate import report_configured_model
    from src.infrastructure.llm.output_cap import capped_config

    if effective.model:
        report_configured_model(canonical_type, effective.model)

    # A stored budget outlives the model it was chosen for (production
    # 2026-10-18: 200 000 kept on a model capped at 128 000, every call
    # refused). The catalogue's vouched cap bounds what is sent.
    return capped_config(effective, llm_type=canonical_type)


def llm_call_timeout_seconds(agent_type: str, *, snapshot: LLMAgentConfig | None = None) -> float:
    """How long ONE call on a slot may last: what the administrator configured.

    The slot's row in ``llm_config_overrides`` wins, its code default stands in
    when the row leaves it empty. It is what the client applies per attempt, and
    every wall clock put around a model call reads it here: only the budget of a
    voice turn, which counts several models and tools, can end a call before the
    time displayed in admin-llm-config (ADR-221 amendment 2026-11-05).

    Args:
        agent_type: The slot.

    Returns:
        The call's bound, in seconds.

    Raises:
        ValueError: The slot is unknown, or declares no time.
    """
    timeout = (snapshot if snapshot is not None else _merged_config(agent_type)).timeout_seconds
    if timeout is None:
        raise ValueError(f"LLM slot '{agent_type}' declares no timeout")
    return timeout


def run_bound_seconds(
    configured_seconds: float,
    *agent_types: str,
    margin_seconds: float = LLM_RUN_BOUND_MARGIN_SECONDS,
) -> float:
    """The bound of work that calls the model: never shorter than those calls.

    A step, a job or a deadline keeps the value the environment gives it, unless
    the slots it surrounds need longer: then each listed call may reach its own
    timeout, with the work around them on top. A loop lists its slot once: it is
    guaranteed one whole call, and the environment's value remains its budget.

    Args:
        configured_seconds: What the environment or a constant asks for.
        *agent_types: The slots the work calls, one after the other; none leaves
            the configured value standing.
        margin_seconds: The time of the work around the calls.

    Returns:
        The bound, in seconds.

    Raises:
        ValueError: A slot is unknown, or declares no time.
    """
    if not agent_types:
        return configured_seconds
    calls = sum(llm_call_timeout_seconds(agent_type) for agent_type in agent_types)
    return max(configured_seconds, calls + margin_seconds)


def llm_defaults_for_slot(agent_type: str, *, settings: Settings | None = None) -> LLMAgentConfig:
    """Resolve the defaults exposed by the admin API and inherited at runtime.

    Args:
        agent_type: The slot.
        settings: Deployment settings. The application snapshot is used by default.

    Returns:
        The deployment defaults backed by the code defaults.

    Raises:
        ValueError: If agent_type is not recognized
    """
    from src.domains.llm_config.constants import LLM_DEFAULTS

    canonical_type = _resolve_canonical_type(agent_type)

    defaults = LLM_DEFAULTS.get(canonical_type)
    if defaults is None:
        raise ValueError(
            f"Unknown agent_type '{agent_type}'. " f"Expected one of: {list(LLM_DEFAULTS.keys())}"
        )
    if canonical_type != WRITING_ASSIST_SLOT:
        return defaults
    if settings is None:
        from src.core.config import get_settings

        settings = get_settings()
    return defaults.model_copy(
        update={
            "max_tokens": settings.writing_assist_output_tokens,
            "writing_input_tokens": settings.writing_assist_input_tokens,
            "writing_framing_tokens": settings.writing_assist_framing_tokens,
        }
    )


def _merged_config(agent_type: str, *, settings: Settings | None = None) -> LLMAgentConfig:
    """Resolve a slot's persisted overrides over its deployment defaults."""
    from src.domains.llm_config.cache import LLMConfigOverrideCache

    canonical_type = _resolve_canonical_type(agent_type)
    defaults = llm_defaults_for_slot(canonical_type, settings=settings)
    override = LLMConfigOverrideCache.get_override(canonical_type)
    return defaults if not override else merge_config(defaults, override)


def chosen_reasoning_level(
    agent_type: str, effective: LLMAgentConfig, default: LLMAgentConfig
) -> ReasoningIntent | None:
    """The reasoning level somebody CHOSE for the model this slot runs, if anybody did.

    A level is a choice when it is the shipped default on its own model, or when
    an administrator stored it. A slot whose override names another model and no
    level keeps its own default level, which the runtime serves through that
    model's ladder on purpose (ADR-245, amendments 2026-09-05 and 2026-12-22):
    nobody chose it for that model, so nothing holds it to that model's ladder.

    Args:
        agent_type: The slot.
        effective: The configuration the slot runs with.
        default: The slot's shipped default.

    Returns:
        The slot's level when it was chosen for this model, ``None`` when it is
        inherited onto another one.
    """
    from src.domains.llm_config.cache import LLMConfigOverrideCache

    if effective.model == default.model:
        return effective.reasoning_effort
    override = LLMConfigOverrideCache.get_override(_resolve_canonical_type(agent_type))
    if override is not None and override.get("reasoning_effort") is not None:
        return effective.reasoning_effort
    return None


def merge_config(defaults: LLMAgentConfig, overrides: dict[str, Any]) -> LLMAgentConfig:
    """Merge DB overrides onto code defaults, producing effective config.

    ``reasoning_effort`` used to need special handling: its SHAPE depended on
    the target model's ``reasoning_widget``, so a Qwen default propagated onto
    a DeepSeek override crashed the typed builder, and two guards existed to
    drop a value that could not be proven compatible. ADR-245 removed the four
    shapes and the builders; one intent fits every model and the translator
    coerces its level to the nearest the model offers.

    So the value is simply inherited. That is not merely simpler, it is more
    faithful in both directions:

    - dropping it silently erased an effort the admin had chosen. Measured
      2026-07-27 — the three background extractors (memory, interests, journal)
      ran with no reasoning block at all, because the admin UI omits a field
      equal to the type's default and the column then stored NULL. A knob that
      cannot express its own default value is a broken knob;
    - and dropping a ``level="none"`` inherited onto a model whose own default
      is thinking-on silently TURNED REASONING ON — the opposite of what the
      operator wrote, and billed accordingly.
    """
    merged = defaults.model_dump()

    for key, value in overrides.items():
        # An empty string is never a valid override value — for `provider` it
        # even fails the LLMAgentConfig Literal and would turn EVERY merge of
        # that row into a 500 at read time. Treat it exactly like None (unset).
        if value is not None and value != "" and key in merged:
            merged[key] = value

    # A model change no longer drops an inherited reasoning value (ADR-245).
    # The two guards that did are gone with the shape-dispatching builders they
    # protected: nothing raises on a mismatch any more, the translator coerces
    # the level to the nearest the new model offers, and it says so. Dropping
    # was the worse answer -- a default of ``level="none"`` inherited onto a
    # model whose own default is thinking-on silently TURNED REASONING ON,
    # which is the opposite of what the operator wrote.
    return LLMAgentConfig(**merged)


def _honours_no_reasoning(config: LLMAgentConfig) -> bool:
    """Whether asking this slot's model for no reasoning stops it from reasoning.

    An UNKNOWN family also answers ``can_disable=True`` -- it carries no claim
    either way -- but its ``none`` translates to no kwarg at all: the model may
    still be thinking, so doubt answers no.

    Args:
        config: The slot's effective configuration.

    Returns:
        True only where the resolved profile declares an off switch.
    """
    from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

    caps = ModelCapabilitiesCache.get(config.model)
    declared = getattr(caps, "reasoning_enum_values", None)
    profile = resolve_reasoning_profile(
        config.provider, config.model, model_levels=tuple(declared) if declared else None
    )
    return profile.can_disable and profile.source != "unknown"


def may_write_its_reasoning(config: LLMAgentConfig) -> bool:
    """Whether a prompt may ask this slot's model to write its reasoning in its answer.

    The newer Claude generations may decline such a request (HTTP 200, no answer,
    category ``reasoning_extraction``: ``ClaudeSurface.refuses_written_reasoning``).
    They think on their own, so the instruction asks for the same deliberation a
    second time and is worth nothing there. A slot whose thinking is switched OFF is
    the exception: the written block is then the only deliberation the model has.
    The vendor exempts no setting, so that slot runs the risk; it was never met with
    the thinking off (0 of 264 browser calls, ADR-310 amendment 2026-12-22), and a
    refusal is counted and named (``react_output_guard``, ``react_runner``).

    Args:
        config: The slot's effective configuration.

    Returns:
        False only for a Claude generation that may decline it and thinks in this slot.
    """
    if config.provider != "anthropic" or not claude_surface(config.model).refuses_written_reasoning:
        return True
    return requested_level(config.reasoning_effort) == "none" and _honours_no_reasoning(config)


def short_answer_config(
    agent_type: str, *, max_tokens: int | None = None, temperature: float | None = None
) -> LLMAgentConfig:
    """The slot's own configuration, asked for a SHORT answer.

    A caller that needs two sentences -- a reminder, a notification body --
    must not size a budget it cannot know: on a model that reasons by default
    the provider bills the thinking inside ``max_tokens`` (OpenAI, Anthropic,
    Gemini and DeepSeek all do), so a small cap buys thinking and no answer.
    Measured 2026-09-12 on ``deepseek-flash``: 150 requested, 150 of
    reasoning, an empty text sent to the person.

    So the call declares what it wants -- no reasoning -- and keeps its small
    answer budget only where the slot's model can honour that (the resolved
    profile's ``can_disable``). Where reasoning is mandatory the slot's own
    budget stays, because a cap that includes the thinking is not a cap on
    the answer; the caller's honesty guard then decides what an empty answer
    means.

    A caller that BORROWS a shared slot (the reminder on ``response``) sizes
    its own answer budget. A caller with a slot of its OWN (the e-mail digest)
    passes none: the slot's ``max_tokens`` — seeded by its default and edited
    by the administrator in ``llm_config_overrides`` (ADR-244) — is the cap,
    and a constant overriding it would be a second authority the admin cannot
    see.

    Args:
        agent_type: The LLM slot (``"response"``, ...).
        max_tokens: The answer budget, applied only where it bounds the answer;
            ``None`` keeps the slot's own.
        temperature: Optional sampling override.

    Returns:
        The slot's effective configuration with the overrides applied.
    """
    from src.core.config import settings as app_settings

    config = get_llm_config_for_agent(app_settings, agent_type)
    updates: dict[str, Any] = {}
    if temperature is not None:
        updates["temperature"] = temperature

    # Doubt keeps the slot's budget: the cap would land on a model that may still
    # be thinking.
    if _honours_no_reasoning(config):
        updates["reasoning_effort"] = ReasoningIntent(level="none")
        if max_tokens is not None:
            updates["max_tokens"] = max_tokens
    return config.model_copy(update=updates)


def get_provider_api_key(provider: str) -> str | None:
    """Get the decrypted API key registered for an LLM/TTS provider.

    Thin core-level facade over the in-memory ``LLMConfigOverrideCache``
    (sync read, no DB round-trip) so that domains can probe provider
    availability without importing the ``llm_config`` domain directly
    (coupling reduction, see ADR-126).

    Args:
        provider: Provider name (e.g. ``"elevenlabs"``, ``"openai"``).

    Returns:
        Decrypted API key string, or ``None`` if not configured.
    """
    from src.domains.llm_config.cache import LLMConfigOverrideCache

    return LLMConfigOverrideCache.get_api_key(provider)


def get_all_llm_configs(settings: Settings) -> dict[str, LLMAgentConfig]:
    """
    Get LLM configs for all registered agent types.

    Returns:
        Dictionary mapping agent_type to LLMAgentConfig
    """
    from src.domains.llm_config.constants import LLM_DEFAULTS

    return {
        agent_type: get_llm_config_for_agent(settings, agent_type) for agent_type in LLM_DEFAULTS
    }


def get_effective_context_window(model: str) -> int:
    """Resolve a model's context window from the DB-backed catalogue, then the table.

    Neither internal source is authoritative on its own. The catalogue carried
    column defaults on 89 of 114 rows (``gpt-5.2`` at 8 192 against a real
    272 000), and ``MODEL_CONTEXT_WINDOWS`` is wrong on 10 of its 56 entries
    (``gpt-5.2`` at 1 047 576, ``claude-opus-4-6`` at 200 000 against
    1 000 000). The **provenance** decides: an ``imported`` or ``verified``
    catalogue row wins; a ``declared`` one falls back to the table, which stays
    the safety net (prefix matching and ``DEFAULT_CONTEXT_WINDOW`` included)
    for models outside the catalogue and for the boot window before the cache
    is loaded.

    Args:
        model: Model identifier as configured (date-suffixed ids are retried
            after ``normalize_model_name``, mirroring ``get_model_profile``).

    Returns:
        Context window in tokens (always > 0).
    """
    from src.core.config.llm import get_model_context_window
    from src.core.llm_utils import normalize_model_name
    from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

    caps = ModelCapabilitiesCache.get(model)
    if caps is None:
        normalized = normalize_model_name(model)
        if normalized != model:
            caps = ModelCapabilitiesCache.get(normalized)

    if (
        caps is not None
        and caps.max_input_tokens > 0
        and caps.capability_provenance != CAPABILITY_PROVENANCE_DECLARED
    ):
        return caps.max_input_tokens

    return get_model_context_window(model)


def get_effective_context_window_for_slot(agent_type: str) -> int:
    """The context window ONE configured slot works with (ADR-278).

    The window used to be resolved from a model NAME alone, and Ollama's came
    from a single instance-wide variable that gave a 4 B tag and a 27 B tag the
    same number. It is now a property of the configured slot, so two slots on
    the same model may legitimately differ — a cheap router and an expensive
    responder want different windows.

    Resolution, first answer wins:

    1. the slot's own ``context_window`` override, when an operator set one;
    2. what the model itself declares — the discovered profile, then a curated
       catalogue row, then the hand-maintained table
       (:func:`get_effective_context_window`).

    Every reader of the window starts from a slot (compaction, the ReAct
    budget, the summarisation middleware, the meetings synthesis), so this is
    the function they call; the per-model reader stays for the catalogue
    surfaces, which have no slot.

    Args:
        agent_type: The LLM slot (``"response"``, ``"react_agent"``, ...).

    Returns:
        Context window in tokens (always > 0).
    """
    return resolve_context_window_for_slot(agent_type).tokens


@dataclass(frozen=True)
class ContextWindowResolution:
    """The window one slot works with, and WHERE it came from (B8).

    The number alone cannot be checked against anything. Which of the three
    sources answered is what a person debugging a live exchange needs: a window
    from the ``table`` is a DEFAULT, not a measurement — that table is wrong on
    10 of its 56 entries — so reading it as the model's own declaration leads to
    the wrong conclusion about why compaction fired.

    Attributes:
        tokens: The window, always > 0.
        source: ``slot_override`` (an operator typed it), ``catalogue`` (a row
            somebody vouched for — ``imported`` or ``verified``, ADR-244) or
            ``table`` (the hand-maintained safety net, prefix matching and the
            global default included).
        slot: The LLM slot this answers for.
        model: The model that slot is configured on.
    """

    tokens: int
    source: str
    slot: str
    model: str


def resolve_context_window_for_slot(
    agent_type: str, *, snapshot: LLMAgentConfig | None = None
) -> ContextWindowResolution:
    """Resolve a slot's context window AND name the source that answered.

    The ONE implementation of ADR-278's resolution:
    :func:`get_effective_context_window_for_slot` returns this function's
    ``tokens``. A second copy would eventually disagree, and the panel would
    publish a window no reader ever used.

    Args:
        agent_type: The LLM slot.

    Returns:
        The resolution.
    """
    from src.core.config import settings as app_settings
    from src.core.config.llm import get_model_context_window
    from src.core.llm_utils import normalize_model_name
    from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

    config = (
        snapshot if snapshot is not None else get_llm_config_for_agent(app_settings, agent_type)
    )
    model = config.model
    # `> 0` and not merely truthy: the write path refuses a zero, and honouring
    # one here would make every turn look over budget.
    if config.context_window and config.context_window > 0:
        return ContextWindowResolution(
            int(config.context_window), "slot_override", agent_type, model
        )

    caps = ModelCapabilitiesCache.get(model)
    if caps is None:
        normalized = normalize_model_name(model)
        if normalized != model:
            caps = ModelCapabilitiesCache.get(normalized)
    if (
        caps is not None
        and caps.max_input_tokens > 0
        and caps.capability_provenance != CAPABILITY_PROVENANCE_DECLARED
    ):
        return ContextWindowResolution(int(caps.max_input_tokens), "catalogue", agent_type, model)

    return ContextWindowResolution(get_model_context_window(model), "table", agent_type, model)
