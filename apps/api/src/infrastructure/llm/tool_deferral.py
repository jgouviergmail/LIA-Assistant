"""Deferred tool loading: one mechanism per provider, declared (ADR-404).

A model whose vendor defers tool loading takes LIA's whole catalogue without
carrying it: the request declares every tool, the model searches for the ones it
needs, and only those enter its context, appended at the END of it (both vendors
document it), so the cached prefix holds from one call and one turn to the next.
Measured on 2026-12-07: the right tool 12 times out of 12 on twelve French
requests, for 8 to 20 times fewer input tokens than binding everything.

One mechanism per PROVIDER, never per model: whether a model defers is a catalogue
column (``llm_models.supports_deferred_tools``), read through the slot's capacity
(``core.tool_capacity``). A provider absent from :data:`DEFERRAL_MECHANISMS` has
none, and the write path refuses the column for its models.

- **OpenAI** (Responses API): every function deferred inside one NAMESPACE per
  group, ``{"type": "tool_search"}`` hosted. The model starts with the namespaces'
  names and descriptions and loads a whole namespace by its name. Names carry a
  prefix: a bare one may be reserved (``browser`` refused).
- **Anthropic**: the BM25 tool search tool, never deferred itself, then every tool
  ``defer_loading``, its group's label leading its description so one search
  reaches a group; the groups are announced in the system prompt by the caller
  (:attr:`DeferralMechanism.announces_groups`). BM25 alone found 9 of 12.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from src.core.constants import (
    ANTHROPIC_TOOL_SEARCH_NAME,
    ANTHROPIC_TOOL_SEARCH_TYPE,
    DEFERRED_TOOLS_GROUP_DESCRIPTION_MAX_CHARS,
    DEFERRED_TOOLS_NAMESPACE_NAME_MAX_CHARS,
    DEFERRED_TOOLS_NAMESPACE_PREFIX,
    OPENAI_TOOL_SEARCH_TOOL,
)

__all__ = [
    "DEFERRAL_MECHANISMS",
    "DeferralMechanism",
    "ToolGroup",
    "bind_deferred_tools",
    "deferral_admissible",
    "deferral_mechanism",
    "namespace_name",
]

_UNSAFE_NAME_CHARS = re.compile(r"[^a-zA-Z0-9_]")


@dataclass(frozen=True, slots=True)
class ToolGroup:
    """Tools the model finds together: one LIA domain, or one section of a large one.

    Attributes:
        name: A stable key, unique among the turn's groups (``reminder``,
            ``setting_meetings``).
        description: What the group is for: what the model reads to decide
            whether to load it.
        tool_names: The group's tools, in their binding order.
    """

    name: str
    description: str
    tool_names: tuple[str, ...]


Binder = Callable[
    [BaseChatModel, Sequence[BaseTool], Sequence[ToolGroup]],
    Runnable[LanguageModelInput, AIMessage],
]


@dataclass(frozen=True, slots=True)
class DeferralMechanism:
    """How one provider defers tool loading.

    Attributes:
        bind: Binds every tool, deferred, to a chat model of that provider.
        announces_groups: Whether the groups must ALSO be listed in the system
            prompt — the provider has no grouping of its own the model reads.
    """

    bind: Binder
    announces_groups: bool


def namespace_name(group: str) -> str:
    """The name a group takes on the wire: prefixed, safe, bounded.

    Args:
        group: The group's key.

    Returns:
        ``lia_`` + the key with every character outside ``[a-zA-Z0-9_]`` replaced,
        cut to the vendor's name length.
    """
    safe = _UNSAFE_NAME_CHARS.sub("_", group)
    return (DEFERRED_TOOLS_NAMESPACE_PREFIX + safe)[:DEFERRED_TOOLS_NAMESPACE_NAME_MAX_CHARS]


def _bounded(description: str) -> str:
    text = " ".join(description.split())
    limit = DEFERRED_TOOLS_GROUP_DESCRIPTION_MAX_CHARS
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _bind_openai(
    llm: BaseChatModel, tools: Sequence[BaseTool], groups: Sequence[ToolGroup]
) -> Runnable[LanguageModelInput, AIMessage]:
    """Every function deferred in its group's namespace, then the hosted search.

    A tool no group holds is still declared, deferred, as a function of its own:
    the vendor searches those by name and description, so none falls out of reach.
    """
    by_name = {tool.name: tool for tool in tools}
    declared: list[dict[str, Any]] = []
    grouped: set[str] = set()
    for group in groups:
        members = [name for name in group.tool_names if name in by_name]
        if not members:
            continue
        grouped.update(members)
        declared.append(
            {
                "type": "namespace",
                "name": namespace_name(group.name),
                "description": _bounded(group.description),
                "tools": [_deferred_function(by_name[name]) for name in members],
            }
        )
    declared.extend(_deferred_function(tool) for tool in tools if tool.name not in grouped)
    return llm.bind_tools([*declared, {"type": OPENAI_TOOL_SEARCH_TOOL}])


def _deferred_function(tool: BaseTool) -> dict[str, Any]:
    """One function in the Responses API's shape, its schema the published one, deferred."""
    return {"type": "function", **convert_to_openai_tool(tool)["function"], "defer_loading": True}


def _bind_anthropic(
    llm: BaseChatModel, tools: Sequence[BaseTool], groups: Sequence[ToolGroup]
) -> Runnable[LanguageModelInput, AIMessage]:
    """The search tool first and never deferred, then every tool deferred and labelled."""
    from langchain_anthropic.chat_models import convert_to_anthropic_tool

    group_of = {name: group.name for group in groups for name in group.tool_names}
    deferred: list[dict[str, Any]] = []
    for tool in tools:
        spec: dict[str, Any] = dict(convert_to_anthropic_tool(tool))
        label = group_of.get(tool.name)
        if label:
            spec["description"] = f"[{label}] {spec.get('description', '')}".rstrip()
        spec["defer_loading"] = True
        deferred.append(spec)
    search = {"type": ANTHROPIC_TOOL_SEARCH_TYPE, "name": ANTHROPIC_TOOL_SEARCH_NAME}
    return llm.bind_tools([search, *deferred])


#: The providers LIA defers tool loading for, and how: the ONE declaration.
DEFERRAL_MECHANISMS: Mapping[str, DeferralMechanism] = MappingProxyType(
    {
        "openai": DeferralMechanism(bind=_bind_openai, announces_groups=False),
        "anthropic": DeferralMechanism(bind=_bind_anthropic, announces_groups=True),
    }
)


def deferral_mechanism(provider: str | None) -> DeferralMechanism | None:
    """The mechanism LIA defers tool loading with on ``provider``, if any.

    Args:
        provider: A provider name (``llm_models.provider``), or None.

    Returns:
        The mechanism, or None when LIA has none for that provider.
    """
    return DEFERRAL_MECHANISMS.get(provider or "")


def deferral_admissible(provider: str | None, supports_tools: bool) -> bool:
    """Whether a model may declare deferred tool loading: the ONE rule (ADR-404).

    It must call tools, and LIA must have a mechanism for its provider; anywhere
    else the column would be inert, a capability shown and never read. The
    write path and the workbook's preview both ask here.

    Args:
        provider: The model's provider.
        supports_tools: Whether the model calls tools.

    Returns:
        True when declaring deferred tool loading means something.
    """
    return supports_tools and deferral_mechanism(provider) is not None


def bind_deferred_tools(
    llm: BaseChatModel,
    provider: str | None,
    tools: Sequence[BaseTool],
    groups: Sequence[ToolGroup],
) -> Runnable[LanguageModelInput, AIMessage] | None:
    """Bind every tool deferred, grouped, by the provider's mechanism.

    Args:
        llm: The chat model of the slot.
        provider: Its provider.
        tools: Every tool the turn offers.
        groups: The tools' groups. A tool in none is still declared and found
            by its own name and description.

    Returns:
        The bound runnable, or None when the provider has no mechanism.
    """
    mechanism = deferral_mechanism(provider)
    if mechanism is None:
        return None
    return mechanism.bind(llm, tools, groups)
