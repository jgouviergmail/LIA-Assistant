"""How many tools the ReAct slot's model takes, and whether frequent exchanges fit (ADR-404).

Frequent exchanges (ADR-308, ADR-311) offer the loop EVERY tool on every turn, so the
next turn reads the prefix back. A model takes them in one of two ways:

- **deferred**: the vendor defers tool loading (``llm_models.supports_deferred_tools``)
  and LIA has a mechanism for its provider (``infrastructure/llm/tool_deferral``) —
  every tool is declared, only the ones the model searches enter its context;
- **eagerly**: every schema in the request, which the model must accept — within its
  declared ceiling (``llm_models.max_tools``, measured: several refuse LIA's catalogue
  with an error, or with an EMPTY response and no error at all) and within the share
  of the slot's window the schemas may take (``react_cross_turn_cache_max_window_fraction``).

This module is the ONE reader of that capacity: the rhythm's door
(``core.exchange_rhythm``), the selector and the binder ask it, never the catalogue.
The instance's ReAct catalogue is published once at boot (:func:`publish_react_catalogue`)
and the forecast reads it. An account's own catalogue differs — the connectors it lacks,
the personal MCP servers it adds — so its turn still checks its own count and counts a
fallback.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass

from src.core.config import settings

__all__ = [
    "REACT_SLOT",
    "CatalogueSize",
    "ToolCapacity",
    "eager_tool_ceiling",
    "every_tool_token_budget",
    "frequent_exchanges_supported",
    "publish_react_catalogue",
    "published_react_catalogue",
    "slot_tool_capacity",
]

#: The slot whose model runs the ReAct loop — the only one frequent exchanges shape.
REACT_SLOT = "react_agent"


@dataclass(frozen=True, slots=True)
class ToolCapacity:
    """What a slot's model takes.

    Attributes:
        defers: It defers tool loading AND LIA has a mechanism for its provider.
        max_tools: The most tools LIA may bind to it eagerly; None = no known ceiling.
    """

    defers: bool
    max_tools: int | None


@dataclass(frozen=True, slots=True)
class CatalogueSize:
    """The instance's ReAct catalogue, measured at boot.

    Attributes:
        tools: How many tools it holds.
        schema_tokens: The tokens their schemas take in one request.
    """

    tools: int
    schema_tokens: int


_UNKNOWN = ToolCapacity(defers=False, max_tools=None)
_published: list[CatalogueSize] = []


def publish_react_catalogue(tools: int, schema_tokens: int) -> None:
    """Record the instance's ReAct catalogue (the agents' boot step, once per worker).

    Args:
        tools: How many tools the global registry offers the ReAct loop.
        schema_tokens: The tokens their schemas take in one request.
    """
    _published[:] = [CatalogueSize(tools=tools, schema_tokens=schema_tokens)]


def published_react_catalogue() -> CatalogueSize | None:
    """The catalogue the boot published, or None before it did (a unit test, a script).

    Returns:
        The published size, or None.
    """
    return _published[0] if _published else None


def slot_tool_capacity(slot: str = REACT_SLOT) -> ToolCapacity:
    """What the model a slot runs takes, read from its effective configuration.

    A model the catalogue does not know (never seeded, or a cache not loaded yet)
    takes what every model took before the capacity was declared: no deferral, no
    ceiling — the turn's own checks stay the bound.

    Args:
        slot: The LLM slot (``LLM_TYPES_REGISTRY`` key).

    Returns:
        The slot model's capacity.
    """
    from src.core.llm_config_helper import get_llm_config_for_agent
    from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache
    from src.infrastructure.llm.tool_deferral import deferral_mechanism

    config = get_llm_config_for_agent(settings, slot)
    profile = ModelCapabilitiesCache.get(config.model) if config.model else None
    if profile is None:
        return _UNKNOWN
    return ToolCapacity(
        defers=profile.supports_deferred_tools and deferral_mechanism(config.provider) is not None,
        max_tools=profile.max_tools,
    )


def eager_tool_ceiling(slot: str = REACT_SLOT) -> int:
    """The most tools a turn may bind eagerly: the operator's cap, then the model's.

    Args:
        slot: The LLM slot.

    Returns:
        ``react_agent_max_tools``, lowered to the model's ceiling when it declares one.
    """
    return _eager_ceiling(slot_tool_capacity(slot))


def _eager_ceiling(capacity: ToolCapacity) -> int:
    """``react_agent_max_tools``, lowered to ``capacity``'s ceiling when it declares one."""
    cap = settings.react_agent_max_tools
    return cap if capacity.max_tools is None else min(cap, capacity.max_tools)


def every_tool_token_budget() -> int | None:
    """Tokens every tool's schemas may take in one call, or None when unknown (ADR-308).

    The ``react_cross_turn_cache_max_window_fraction`` share of the ReAct slot's own
    window (ADR-278). An unknown or unreadable window sets no budget: the counts
    still bound the binding.

    Returns:
        The budget in tokens, or None.
    """
    window = 0
    # Best-effort read: a catalogue hiccup leaves the counts as the only bound,
    # never breaks the turn.
    with contextlib.suppress(Exception):
        from src.core.llm_config_helper import get_effective_context_window_for_slot

        window = get_effective_context_window_for_slot(REACT_SLOT)
    if window <= 0:
        return None
    return int(window * settings.react_cross_turn_cache_max_window_fraction)


def frequent_exchanges_supported() -> bool:
    """Whether the ReAct slot's model can be offered every tool on every turn.

    Deferred: always. Eagerly: when the eager ceiling the turn applies — the
    operator's cap lowered to the model's — holds the instance's catalogue, and
    the catalogue's schemas fit the allowed share of the slot's window: otherwise
    every frequent turn would keep the relevance selection, a rhythm offered and
    never run. Before the boot published the catalogue, a declared model ceiling
    is read as refusing it — the ceilings LIA declares were measured on the
    whole catalogue.

    Returns:
        True when frequent exchanges can bind every tool with this model.
    """
    capacity = slot_tool_capacity(REACT_SLOT)
    if capacity.defers:
        return True
    catalogue = published_react_catalogue()
    if catalogue is None:
        return capacity.max_tools is None
    if catalogue.tools > _eager_ceiling(capacity):
        return False
    budget = every_tool_token_budget()
    return budget is None or catalogue.schema_tokens <= budget
