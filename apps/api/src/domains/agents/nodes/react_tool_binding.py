"""How the ReAct loop offers its tools: eagerly, or every tool deferred and grouped (ADR-404).

With a model whose vendor defers tool loading, every tool is DECLARED on every turn,
whatever its rhythm (amendment 2026-12-12), and none weighs on the request until the model
searches it: it starts with the GROUPS only. A group is one LIA domain
(``DOMAIN_REGISTRY``, with its own description); a domain whose tools declare several
binding units is one group per unit — a hosted search loads a group whole, and the
settings alone hold 203 tools in 44 units (2026-12-07). A capability of no domain has a
group of its own, described by what its tools are for. A domain's own words say what it is
for, never each of its tools: its group says so, and those tools are named after them
(``group_announcement``, amendment 2026-12-25). Groups follow the tools' order, so the
bytes repeat from one turn to the next and the cached prefix holds.

OpenAI reads each group as a namespace; Anthropic has no grouping of its own, so the
groups are announced in the STATIC part of the system prompt (``ToolGroups``), where
frequent exchanges keep them in the cached prefix (measured: BM25 search 9/12 alone,
12/12 with the groups announced).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import structlog
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool

from src.core.constants import (
    DEFERRED_TOOLS_UNIT_SPLIT_MIN,
    DEFERRED_TOOLS_UNOWNED_GROUP,
    DYNAMIC_CONTEXT_MARKER,
)
from src.core.context import get_request_tool_manifests, user_mcp_tools_ctx
from src.domains.agents.nodes.initiative_prompt_parts import tool_purpose
from src.domains.agents.nodes.react_turn_layout import react_slot_provider
from src.domains.agents.prompts import render_context_section
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY, home_domain
from src.infrastructure.llm.tool_deferral import (
    ToolGroup,
    bind_deferred_tools,
    deferral_mechanism,
    group_announcement,
)

logger = structlog.get_logger(__name__)

__all__ = ["bind_turn_tools", "tool_groups", "tool_groups_block", "with_tool_groups"]

#: A tool on its way to a group: its name, its manifest (None when nobody declared it),
#: its own description.
_Member = tuple[str, Any, str]


def _manifests_by_name() -> dict[str, Any]:
    """The turn's manifests, the person's expanded MCP tools' own included."""
    manifests: dict[str, Any] = {m.name: m for m in get_request_tool_manifests()}
    user_tools = user_mcp_tools_ctx.get()
    if user_tools is not None:
        for name, manifest in user_tools.reactive_tool_manifests.items():
            manifests.setdefault(name, manifest)
    return manifests


def _purposes_group(name: str, members: Sequence[_Member], lead: str = "") -> ToolGroup:
    """A group said by what each of its tools is for: their first sentences, each once."""
    seen = dict.fromkeys(
        tool_purpose(getattr(manifest, "description", None) or description)
        for _name, manifest, description in members
    )
    words = lead + " ".join(purpose for purpose in seen if purpose)
    return ToolGroup(name, words, tuple(tool for tool, _m, _d in members), says_every_tool=True)


def _domain_group(key: str, members: Sequence[_Member]) -> ToolGroup:
    """Tools under their domain's own words, or their purposes where no domain holds them."""
    config = DOMAIN_REGISTRY.get(key)
    if config is None:
        return _purposes_group(key, members)
    return ToolGroup(key, config.description, tuple(tool for tool, _m, _d in members))


def _domain_groups(key: str, members: Sequence[_Member]) -> list[ToolGroup]:
    """One group for a domain, or one per binding unit when it declares several."""
    units = sorted({unit for _n, m, _d in members if (unit := getattr(m, "binding_unit", None))})
    if len(units) < DEFERRED_TOOLS_UNIT_SPLIT_MIN:
        return [_domain_group(key, members)]
    loose = [member for member in members if not getattr(member[1], "binding_unit", None)]
    groups = [_domain_group(key, loose)] if loose else []
    for unit in units:
        unit_members = [
            member for member in members if getattr(member[1], "binding_unit", None) == unit
        ]
        lead = f"{key} ({unit.replace('_', ' ')}): "
        groups.append(_purposes_group(f"{key}_{unit}", unit_members, lead))
    return groups


def tool_groups(tools: Sequence[BaseTool]) -> tuple[ToolGroup, ...]:
    """The turn's tools, grouped by LIA domain (one group per unit of a large one).

    Every tool lands in exactly one group, in the tools' order.

    Args:
        tools: The tools the turn offers.

    Returns:
        The groups, in the order their first tool comes.
    """
    manifests = _manifests_by_name()
    by_key: dict[str, list[_Member]] = {}
    for tool in tools:
        manifest = manifests.get(tool.name)
        key = home_domain(getattr(manifest, "agent", "") or "") or DEFERRED_TOOLS_UNOWNED_GROUP
        by_key.setdefault(key, []).append((tool.name, manifest, tool.description or ""))
    return tuple(group for key, members in by_key.items() for group in _domain_groups(key, members))


def tool_groups_block(groups: Sequence[ToolGroup]) -> str:
    """The groups announced to a model whose provider has no grouping of its own.

    Args:
        groups: The tools' groups (:func:`tool_groups`).

    Returns:
        The ``ToolGroups`` section, one line a group; empty when there is none.
    """
    lines = "\n".join(f"- {group.name}: {group_announcement(group)}" for group in groups)
    return render_context_section("tool_groups", lines, "react_context_lines")


def with_tool_groups(prompt: str, tools: Sequence[BaseTool], *, deferred: bool) -> str:
    """The prompt, with the groups announced when the provider has no grouping of its own.

    Placed at the end of the STATIC part, before the dynamic-context marker:
    frequent exchanges keep that part leading and identical from one turn to the
    next, so the announcement is read back from the cache.

    Args:
        prompt: The rendered ReAct system prompt.
        tools: The tools the turn offers.
        deferred: Whether the turn defers tool loading.

    Returns:
        The prompt, unchanged unless the slot's provider needs the groups announced.
    """
    mechanism = deferral_mechanism(react_slot_provider()) if deferred else None
    if mechanism is None or not mechanism.announces_groups or not tools:
        return prompt
    block = tool_groups_block(tool_groups(tools))
    if not block:
        return prompt
    at = prompt.find(DYNAMIC_CONTEXT_MARKER)
    if at < 0:
        return f"{prompt}\n\n{block}"
    return f"{prompt[:at].rstrip()}\n\n{block}\n\n{prompt[at:]}"


def bind_turn_tools(
    llm: BaseChatModel, tools: Sequence[BaseTool], *, deferred: bool
) -> Runnable[LanguageModelInput, AIMessage]:
    """Bind the turn's tools: every one deferred and grouped, or eagerly.

    Args:
        llm: The ReAct slot's chat model.
        tools: The tools the turn offers.
        deferred: Whether the turn defers tool loading (``deferred_tool_loading``).

    Returns:
        The bound runnable.
    """
    if deferred:
        provider = react_slot_provider()
        bound = bind_deferred_tools(llm, provider, tools, tool_groups(tools))
        if bound is not None:
            return bound
        # The capacity said the slot defers; its provider changed under the
        # turn (an administrator's edit between two calls). Bind eagerly and say so.
        logger.warning("react_tool_deferral_unavailable", provider=provider)
    return llm.bind_tools(tools)
