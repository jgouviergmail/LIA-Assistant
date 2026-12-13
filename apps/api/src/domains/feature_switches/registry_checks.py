"""Boot checks that every name the capability registry declares exists (ADR-085).

A switch whose agents, tools or binding units are misspelled would hide NOTHING while
looking like it works. Read through the registry MODULE at call time (its specs, its
deployment ceiling), so a test patching the registry is what these checks read.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.domains.feature_switches import registry as capabilities

if TYPE_CHECKING:
    from src.domains.agents.registry import AgentRegistry


def assert_capability_tools_exist(registry: AgentRegistry) -> None:
    """Refuse to boot when a named tool or binding unit does not exist.

    The sibling of :func:`assert_capability_agents_exist`, for the two
    capabilities that own no agent (delegation lives in the graph, the sandbox
    is one tool). A misspelled name would hide NOTHING while looking like it
    works: the planner would keep offering a tool an operator switched off, and
    the only symptom would be a plan dying at call time (ADR-085 doctrine).

    Flag-gated capabilities are skipped when their deployment flag is off,
    exactly as the agent guard reasons: their manifests are legitimately absent
    and demanding them would fail a valid configuration.

    Args:
        registry: The populated agent registry.

    Raises:
        AssertionError: Listing every unknown tool or binding unit per capability.
    """
    manifests = registry.list_tool_manifests()
    known = {manifest.name for manifest in manifests}
    known_units = {manifest.binding_unit for manifest in manifests}
    problems = [
        f"{capability.value} -> unknown tool '{tool}'"
        for capability, spec in capabilities.CAPABILITY_SPECS.items()
        if capabilities.deployment_allows(capability)
        for tool in spec.tools
        if tool not in known
    ]
    problems.extend(
        f"{capability.value} -> unknown binding unit '{unit}'"
        for capability, spec in capabilities.CAPABILITY_SPECS.items()
        if capabilities.deployment_allows(capability)
        for unit in spec.binding_units
        if unit not in known_units
    )
    assert not problems, "Capability registry names tools that are not registered: " + "; ".join(
        sorted(problems)
    )


def assert_capability_agents_exist(registry: AgentRegistry) -> None:
    """Refuse to boot when a capability names an agent that does not exist.

    A switch whose agents are misspelled would filter nothing while looking
    like it works (ADR-085 doctrine).

    Checked against the CATALOGUE (the manifests the planner is offered),
    not against the executable agent list: several capabilities ship a
    manifest with no LangGraph agent behind it — image generation is a direct
    tool call, and filtering it means removing it from the catalogue.

    Flag-gated capabilities are skipped when their deployment flag is off:
    their manifests are legitimately absent, and demanding them would make
    the boot fail on a perfectly valid configuration.

    Args:
        registry: The populated agent registry.

    Raises:
        AssertionError: Listing every capability/agent pair that is unknown.
    """
    known = {manifest.name for manifest in registry.list_agent_manifests()}
    problems = [
        f"{capability.value} -> unknown agent '{agent}'"
        for capability, spec in capabilities.CAPABILITY_SPECS.items()
        if capabilities.deployment_allows(capability)
        for agent in spec.agents
        if agent not in known
    ]
    assert not problems, "Capability registry names agents that are not registered: " + "; ".join(
        sorted(problems)
    )
