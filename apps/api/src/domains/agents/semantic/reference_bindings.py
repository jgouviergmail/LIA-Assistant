"""Preserve the identity selected by an actual scalar reference resolution."""

from collections.abc import Mapping

from langchain_core.runnables import RunnableConfig

from src.domains.agents.registry.value_contracts import SemanticContractError
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.semantic.reference_sites import (
    plain_reference,
    selected_reference_sources,
    template_reference,
)
from src.domains.agents.semantic.registry_value_bindings import config_with_registry_bindings
from src.domains.agents.semantic.schema_paths import SchemaBudget
from src.domains.agents.semantic.site_meaning import unadmitted_sources
from src.domains.agents.semantic.value_bindings import (
    SEMANTIC_STEP_TOOLS_KEY,
    SEMANTIC_UNADMITTED_SOURCES_KEY,
)


def preserve_reference_values(
    value: object, *, budget: SchemaBudget | None = None, depth: int = 0
) -> object:
    """Route pure native references through the existing resolver before text templating."""
    budget = budget or SchemaBudget()
    budget.visit(depth)
    if isinstance(value, dict):
        return {
            key: preserve_reference_values(child, budget=budget, depth=depth + 1)
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [preserve_reference_values(child, budget=budget, depth=depth + 1) for child in value]
    if isinstance(value, str):
        pure, reference = template_reference(value.strip())
        if pure:
            canonical = plain_reference(reference)
            if canonical is None:
                raise SemanticContractError("Pure reference has no supported source path")
            return canonical
    return plain_reference(value) or value


def parameters_before_interpolation(
    parameters: Mapping[str, object], *, native: bool
) -> dict[str, object]:
    """Preserve native reference kinds without changing MCP's historical text rendering."""
    return {
        name: preserve_reference_values(value) if native else value
        for name, value in parameters.items()
    }


def config_with_resolved_bindings(
    config: RunnableConfig,
    *,
    tool_name: str,
    original_arguments: Mapping[str, object],
    resolved_arguments: Mapping[str, object],
    completed_steps: Mapping[str, object],
    context: Mapping[str, object],
    registry: Mapping[str, object],
) -> RunnableConfig:
    """Attach proof selected before interpolation, checked against canonical payloads.

    A chained value no card selection holds (a structured copy, a card of an earlier
    turn, a registry item by position) is judged by its declared meaning: the paths
    its role refuses travel beside the bindings, for the guard (ADR-335, 2026-12-06).
    """
    selected = selected_reference_sources(original_arguments, completed_steps, context)
    bound = config_with_registry_bindings(
        config, registry, tool_name, resolved_arguments, selected_sources=selected
    )
    consumer = available_manifest(tool_name)
    if consumer is None or consumer.mcp_origin is not None:
        return bound
    configurable = bound.get("configurable") or {}
    step_tools = configurable.get(SEMANTIC_STEP_TOOLS_KEY)
    refused = unadmitted_sources(
        consumer,
        original_arguments,
        selected,
        step_tools=step_tools if isinstance(step_tools, dict) else {},
        registry=registry,
    )
    if not refused:
        return bound
    return {**bound, "configurable": {**configurable, SEMANTIC_UNADMITTED_SOURCES_KEY: refused}}
