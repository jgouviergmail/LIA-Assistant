"""Preserve the identity selected by an actual scalar reference resolution."""

import re
from collections.abc import Iterator, Mapping

from jinja2 import Environment, TemplateSyntaxError, nodes
from langchain_core.runnables import RunnableConfig

from src.domains.agents.registry.semantic_schema_inventory import property_path
from src.domains.agents.registry.value_contracts import SemanticContractError
from src.domains.agents.semantic.registry_value_bindings import config_with_registry_bindings
from src.domains.agents.semantic.schema_paths import SchemaBudget

_REFERENCE = re.compile(r"\$(steps|context)\.([A-Za-z_][A-Za-z_0-9]*)(\..+)")
_PATH_PART = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)((?:\[\d+\])*)")
_FIELD = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
# Parses, never renders. Escaping is on all the same: it changes nothing a parse returns,
# and an environment that could emit raw markup would be one reuse away from doing it.
_REFERENCE_PARSER = Environment(autoescape=True)


def _access_suffix(node: nodes.Getattr | nodes.Getitem) -> str | None:
    """Translate only access forms the existing reference resolver represents exactly."""
    key = (
        node.attr
        if isinstance(node, nodes.Getattr)
        else (node.arg.value if isinstance(node.arg, nodes.Const) else None)
    )
    if isinstance(key, str) and _FIELD.fullmatch(key):
        return "." + key
    if type(key) is int and key >= 0:
        return f"[{key}]"
    return None


def _single_template_expression(value: str) -> nodes.Expr | None:
    """Read one Jinja expression with the library parser, without evaluating it."""
    if not (value.startswith("{{") and value.endswith("}}")):
        return None
    try:
        parsed = _REFERENCE_PARSER.parse(value)
    except TemplateSyntaxError:
        return None  # The existing template evaluator owns syntax refusals.
    if len(parsed.body) != 1 or not isinstance(parsed.body[0], nodes.Output):
        return None
    output = parsed.body[0]
    if len(output.nodes) != 1:
        return None
    return output.nodes[0]


def _template_reference(value: str) -> tuple[bool, str | None]:
    """Classify a pure access without evaluating Jinja or reading any source value."""
    node = _single_template_expression(value)
    suffixes: list[str | None] = []
    budget = SchemaBudget()
    while isinstance(node, nodes.Getattr | nodes.Getitem):
        budget.visit(len(suffixes))
        suffixes.append(_access_suffix(node))
        node = node.node
    if not isinstance(node, nodes.Name) or node.name not in {"steps", "context"}:
        return False, None
    if not suffixes or any(part is None for part in suffixes):
        return True, None
    return True, "$" + node.name + "".join(part for part in reversed(suffixes) if part)


def _raw_reference(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    pure, reference = _template_reference(value)
    return reference if pure else value if value.startswith("$") else None


def plain_reference(value: object) -> str | None:
    """Canonicalize only a direct field/index reference, never a Jinja transformation."""
    reference = _raw_reference(value)
    match = _REFERENCE.fullmatch(reference) if reference is not None else None
    if match is None:
        return None
    parts = match[3].removeprefix(".").split(".")
    if len(parts) > 48 or not all(_PATH_PART.fullmatch(part) for part in parts):
        return None
    return reference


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
        pure, reference = _template_reference(value.strip())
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


def _reference_leaves(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(key, str):
                yield from _reference_leaves(child, property_path(path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _reference_leaves(child, f"{path}[{index}]")
    elif (reference := plain_reference(value)) is not None:
        yield path, reference


def _read_part(value: object, part: re.Match[str]) -> object:
    if not isinstance(value, dict):
        return None
    child = value.get(part[1])
    for raw_index in re.findall(r"\[(\d+)\]", part[2]):
        index = int(raw_index)
        if not isinstance(child, list) or index >= len(child):
            return None
        child = child[index]
    return child


def _canonical_leaf_reference(value: object, path: str) -> str | None:
    parts = path.removeprefix(".").split(".")
    if len(parts) > 48:
        return None
    identity: str | None = None
    tail: list[str] = []
    for field in parts:
        part = _PATH_PART.fullmatch(field)
        if part is None:
            return None
        if isinstance(value, dict) and isinstance(value.get("_registry_id"), str):
            identity = value["_registry_id"]
            tail = []
        if identity:
            tail.append(field)
        value = _read_part(value, part)
    return f"$registry.{identity}.{'.'.join(tail)}" if identity and tail else None


def selected_reference_sources(
    arguments: Mapping[str, object],
    completed_steps: Mapping[str, object],
    context: Mapping[str, object],
) -> dict[str, str]:
    """Only plain references retain provenance; transformed text is not a typed fact."""
    selected: dict[str, str] = {}
    for path, reference in _reference_leaves(arguments):
        match = _REFERENCE.fullmatch(reference)
        if match is None:
            continue
        root = completed_steps if match[1] == "steps" else context
        canonical = _canonical_leaf_reference(root.get(match[2]), match[3])
        if canonical is not None:
            selected[path] = canonical
    return selected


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
    """Attach proof selected before interpolation, checked against canonical payloads."""
    return config_with_registry_bindings(
        config,
        registry,
        tool_name,
        resolved_arguments,
        selected_sources=selected_reference_sources(original_arguments, completed_steps, context),
    )
