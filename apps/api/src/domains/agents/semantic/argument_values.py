"""Read actual argument values at the semantic leaves their selected schema declares."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.registry.semantic_schema_inventory import property_path
from src.domains.agents.semantic.manifest_semantics import parameter_semantic_leaves
from src.domains.agents.semantic.schema_paths import SchemaBudget, schema_shape_matches
from src.domains.agents.semantic.value_bindings import ScalarValue


@dataclass(frozen=True)
class SemanticArgumentValue:
    """One scalar, at its concrete path, under its own declared semantic contract."""

    parameter: ParameterSchema
    path: str
    value: ScalarValue


def _values(
    value: object, path: str, budget: SchemaBudget, depth: int = 0
) -> Iterator[tuple[str, object]]:
    budget.visit(depth)
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(key, str):
                yield from _values(child, property_path(path, key), budget, depth + 1)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _values(child, f"{path}[{index}]", budget, depth + 1)


def semantic_argument_values(
    manifest: ToolManifest, arguments: Mapping[str, object], *, include_null: bool = False
) -> Iterator[SemanticArgumentValue]:
    """Keep actual positions and applicable roles; never reinterpret a container as text.

    Args:
        manifest: The consumer.
        arguments: The call's arguments, resolved or as written.
        include_null: Also yield a ``None`` at a leaf whose schema refuses null: a
            chained source that resolved to nothing is judged there (ADR-335,
            ``empty_source``) instead of reaching the tool unread.

    Yields:
        Each scalar at its concrete path, with the leaf's contract.
    """
    budget = SchemaBudget()
    for parent in manifest.parameters:
        if parent.name not in arguments:
            continue
        value = arguments[parent.name]
        values = dict(_values(value, parent.name, budget))
        for leaf in parameter_semantic_leaves(parent, value):
            if leaf.path not in values:
                continue
            selected = values[leaf.path]
            if not (include_null and selected is None) and not schema_shape_matches(
                leaf.parameter.schema, selected
            ):
                continue
            # A root array annotation describes its elements, not a serialized array.
            candidates = (
                [(f"{leaf.path}[{index}]", child) for index, child in enumerate(selected)]
                if isinstance(selected, list)
                else [(leaf.path, selected)]
            )
            for path, scalar in candidates:
                if scalar is None or isinstance(scalar, str | int | float | bool):
                    yield SemanticArgumentValue(leaf.parameter, path, scalar)
