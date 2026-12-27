"""The model families a measurement asks, named one way for every bench.

A measurement concludes over several families, never over one model: a bench is
told which with ``--models provider:model[@level],...`` and asks each through the
slot's own configuration, with only the provider, the model and the reasoning
level replaced. Without a family named, the instance's own slot is asked, as the
database configures it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, cast

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import LLMResult

from src.core.config import settings
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import get_llm_config_for_agent, may_write_its_reasoning
from src.core.reasoning_intent import LEVELS, Level, ReasoningIntent
from src.infrastructure.cache.pricing_cache import (
    get_cached_cost_usd_eur,
    refresh_pricing_cache,
)
from src.infrastructure.llm.factory import LLMType, get_llm
from src.infrastructure.llm.output_refusal import discarded_reason
from src.infrastructure.llm.output_truncation import is_output_truncated
from src.infrastructure.llm.usage_metadata import (
    model_name_of,
    model_name_of_response,
    tokens_from_usage_metadata,
)


async def prepare_bench() -> None:
    """Load what a paid bench reads before its first call, as the API does at boot.

    The provider keys live in the database (the in-memory override cache): a bench
    that skips this asks every family with the environment's placeholder key. The
    capabilities cache decides each model's options, the tariffs price each answer.
    """
    from src.domains.llm_config.cache import LLMConfigOverrideCache
    from src.infrastructure.database.session import get_db_context
    from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

    async with get_db_context() as db:
        await LLMConfigOverrideCache.load_from_db(db)
        await ModelCapabilitiesCache.load_from_db(db)
    await refresh_pricing_cache()


#: One family: a provider, its model, and the reasoning level asked of it.
Family = tuple[str, str, Level]


def parse_families(spec: str | None) -> list[Family | None]:
    """The families named; ``None`` stands for the instance's own slot.

    Args:
        spec: ``provider:model[@level],...``, or nothing.

    Returns:
        One entry per family, in the order named.

    Raises:
        SystemExit: A reasoning level the ladder does not hold.
    """
    if not spec:
        return [None]
    parsed: list[Family | None] = []
    for item in spec.split(","):
        head, _, raw = item.partition("@")
        provider, _, model = head.partition(":")
        level = raw.strip() or "provider_default"
        if level not in LEVELS:
            raise SystemExit(f"unknown reasoning level '{level}' (one of {', '.join(LEVELS)})")
        parsed.append((provider.strip(), model.strip(), cast(Level, level)))
    return parsed


def named_families(spec: str) -> list[Family]:
    """The families of a bench that asks no slot as configured: each one is named.

    Args:
        spec: ``provider:model[@level],...``.

    Returns:
        One entry per family, in the order named.

    Raises:
        SystemExit: No family named, or a reasoning level the ladder does not hold.
    """
    families = [family for family in parse_families(spec) if family is not None]
    if not families:
        raise SystemExit("--models names no family (provider:model[@level],...)")
    return families


def family_llm(
    slot: LLMType, family: Family | None, *, temperature: float | None = None
) -> tuple[str, BaseChatModel, LLMAgentConfig]:
    """The slot's model, or another family on the slot's own settings.

    Args:
        slot: The LLM slot whose settings are kept.
        family: The family to ask, or None for the slot as configured.
        temperature: The one setting a bench may replace besides the family —
            a JUDGE samples greedily (0.0), or it reads the same answer two ways.

    Returns:
        The model's name, the model, and the configuration it was built from.
    """
    config = get_llm_config_for_agent(settings, slot)
    update: dict[str, object] = {} if temperature is None else {"temperature": temperature}
    if family is None:
        if not update:
            llm = get_llm(slot)
            return model_name_of(llm) or slot, llm, config
        override = config.model_copy(update=update)
        llm = get_llm(slot, config_override=override)
        return model_name_of(llm) or slot, llm, override
    provider, model, level = family
    override = config.model_copy(
        update={
            **update,
            "provider": provider,
            "model": model,
            "reasoning_effort": ReasoningIntent(level=level),
        }
    )
    return model, get_llm(slot, config_override=override), override


def loop_model(
    family: Family, *, temperature: float, max_tokens: int
) -> tuple[BaseChatModel, bool]:
    """A family asked as the ReAct loop's model, and what the loop's prompt may ask of it.

    The loop asks a model to write its reasoning only where the model takes the request
    (``may_write_its_reasoning``): a bench rendering the prompt without that answer
    concludes on a text production does not send this family.

    Args:
        family: The family to ask.
        temperature: The bench's own sampling temperature.
        max_tokens: The bench's own output budget.

    Returns:
        The model, and the ``written_reasoning`` its system prompt is rendered with.
    """
    provider, model, level = family
    config = LLMAgentConfig(
        provider=provider,
        model=model,
        temperature=temperature,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=max_tokens,
        reasoning_effort=ReasoningIntent(level=level),
    )
    return get_llm("react_agent", config_override=config), may_write_its_reasoning(config)


def not_kept(response: BaseMessage) -> str | None:
    """Why the ReAct loop keeps nothing of a reply, or None when it keeps it.

    A bench playing the loop stops there, as the loop does (``react_output_guard``): the
    words of such a reply are no answer, and none of its calls runs.
    """
    if (reason := discarded_reason(response)) is not None:
        return f"declined: {reason}"
    return "cut at the output budget" if is_output_truncated(response) else None


@dataclass(frozen=True)
class Priced:
    """What one model response cost, as the platform's tariffs price it."""

    tokens_in: int
    tokens_out: int
    cost_usd: float
    cost_eur: float


def price_response(response: BaseMessage, model: str) -> Priced:
    """Price one direct response from its own usage, at the model that ANSWERED.

    Args:
        response: The model's message, carrying its ``usage_metadata``.
        model: The model asked — priced only when the response names none.

    Returns:
        Its tokens and its cost in USD and EUR (the pricing cache must be loaded).
    """
    usage = tokens_from_usage_metadata(getattr(response, "usage_metadata", None))
    cost_usd, cost_eur = get_cached_cost_usd_eur(
        model_name_of_response(response) or model,
        usage.prompt,
        usage.completion,
        usage.cached,
        cache_write_tokens=usage.cache_write,
    )
    return Priced(usage.prompt, usage.completion, cost_usd, cost_eur)


def cold_cost_eur(response: BaseMessage, model: str) -> float:
    """What one response would have cost had nothing been read from the provider's cache.

    A bench asks its calls minutes apart at most, so every call after the first reads the
    prompt's static part from the provider's cache; a call that leaves alone — one mail
    arriving, one notification — finds that cache expired. An ESTIMATE from the response's
    own usage: what it read from the cache is priced as input again, and written again
    where the tariff bills a write (the write surcharge is the tariff's, one for a
    provider that bills none).

    Args:
        response: The model's message, carrying its ``usage_metadata``.
        model: The model asked — priced only when the response names none.

    Returns:
        The cost in EUR (the pricing cache must be loaded).
    """
    usage = tokens_from_usage_metadata(getattr(response, "usage_metadata", None))
    _usd, cost_eur = get_cached_cost_usd_eur(
        model_name_of_response(response) or model,
        usage.prompt + usage.cached,
        usage.completion,
        0,
        cache_write_tokens=max(usage.cached, usage.cache_write),
    )
    return cost_eur


@dataclass(eq=False)
class UsageCapture(AsyncCallbackHandler):
    """What the calls made under one config cost, read where LangChain hands each response.

    A bench that asks through a production door (``get_structured_output``) is handed the
    parsed answer, never the model's message: passed as a callback of the call's config,
    this keeps every response the door received, so its usage is the provider's own.

    Hashed by identity (``eq=False``): a provider's native structured output keeps its
    callbacks in a set, and an unhashable handler fails every call there.
    """

    responses: list[BaseMessage] = field(default_factory=list)

    async def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        """Keep the message of every generation that carries one."""
        for generations in response.generations:
            for generation in generations:
                message = getattr(generation, "message", None)
                if isinstance(message, BaseMessage):
                    self.responses.append(message)

    def priced(self, model: str) -> Priced:
        """Everything the calls cost together, each priced at the model that answered.

        Args:
            model: The model asked — priced only when a response names none.

        Returns:
            The summed tokens and costs (the pricing cache must be loaded).
        """
        parts = [price_response(message, model) for message in self.responses]
        return Priced(
            sum(part.tokens_in for part in parts),
            sum(part.tokens_out for part in parts),
            sum(part.cost_usd for part in parts),
            sum(part.cost_eur for part in parts),
        )

    def cached_tokens(self) -> int:
        """The prompt tokens the calls read from the provider's cache, priced apart."""
        return sum(
            tokens_from_usage_metadata(getattr(message, "usage_metadata", None)).cached
            for message in self.responses
        )

    def cold_eur(self, model: str) -> float:
        """What the calls would have cost with nothing read from the cache (an estimate).

        Args:
            model: The model asked — priced only when a response names none.

        Returns:
            The summed :func:`cold_cost_eur` of every response.
        """
        return sum(cold_cost_eur(message, model) for message in self.responses)
