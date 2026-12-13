"""How the ReAct loop offers its tools: eagerly, or every tool deferred and grouped (ADR-404).

With a model whose vendor defers tool loading, every tool is DECLARED on every turn,
whatever its rhythm (amendment 2026-12-12), and none weighs on the request until the model
searches it: it starts with the GROUPS only. A group is one LIA domain
(``DOMAIN_REGISTRY``, with its own description); a domain whose tools declare several
binding units is one group per unit — a hosted search loads a group whole, and the
settings alone hold 203 tools in 44 units (2026-12-07). A tool of no domain is grouped
with its agent's, described by what its tools are for. Groups follow the tools' order, so
the bytes repeat from one turn to the next and the cached prefix holds.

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
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.infrastructure.llm.tool_deferral import (
    ToolGroup,
    bind_deferred_tools,
    deferral_mechanism,
)

logger = structlog.get_logger(__name__)

__all__ = ["bind_turn_tools", "tool_groups", "with_tool_groups"]


def _manifests_by_name() -> dict[str, Any]:
    """The turn's manifests, the person's expanded MCP tools' own included."""
    manifests: dict[str, Any] = {m.name: m for m in get_request_tool_manifests()}
    user_tools = user_mcp_tools_ctx.get()
    if user_tools is not None:
        for name, manifest in user_tools.reactive_tool_manifests.items():
            manifests.setdefault(name, manifest)
    return manifests


def _purposes(members: Sequence[tuple[str, Any, str]]) -> str:
    """What a set of tools is for: their first sentences, each once."""
    seen = dict.fromkeys(
        tool_purpose(getattr(manifest, "description", None) or description)
        for _name, manifest, description in members
    )
    return " ".join(purpose for purpose in seen if purpose)


def _domain_groups(key: str, members: Sequence[tuple[str, Any, str]]) -> list[ToolGroup]:
    """One group for a domain, or one per binding unit when it declares several."""
    config = DOMAIN_REGISTRY.get(key)
    description = config.description if config is not None else _purposes(members)
    units = sorted({unit for _n, m, _d in members if (unit := getattr(m, "binding_unit", None))})
    if len(units) < DEFERRED_TOOLS_UNIT_SPLIT_MIN:
        return [ToolGroup(key, description, tuple(name for name, _m, _d in members))]
    groups: list[ToolGroup] = []
    loose = tuple(name for name, m, _d in members if not getattr(m, "binding_unit", None))
    if loose:
        groups.append(ToolGroup(key, description, loose))
    for unit in units:
        unit_members = [
            member for member in members if getattr(member[1], "binding_unit", None) == unit
        ]
        groups.append(
            ToolGroup(
                f"{key}_{unit}",
                f"{key} ({unit.replace('_', ' ')}): {_purposes(unit_members)}",
                tuple(name for name, _m, _d in unit_members),
            )
        )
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
    domain_of = {
        agent: key for key, config in DOMAIN_REGISTRY.items() for agent in config.agent_names
    }
    by_key: dict[str, list[tuple[str, Any, str]]] = {}
    for tool in tools:
        manifest = manifests.get(tool.name)
        agent = str(getattr(manifest, "agent", "") or "")
        key = domain_of.get(agent) or agent.removesuffix("_agent") or DEFERRED_TOOLS_UNOWNED_GROUP
        by_key.setdefault(key, []).append((tool.name, manifest, tool.description or ""))
    return tuple(group for key, members in by_key.items() for group in _domain_groups(key, members))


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
    lines = "\n".join(f"- {group.name}: {group.description}" for group in tool_groups(tools))
    block = render_context_section("tool_groups", lines, "react_context_lines")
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
