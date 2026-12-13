"""Closed ontology references and exact role relations, shared by startup and CI."""

import re
from collections.abc import Collection, Iterable

from src.domains.agents.data_registry.card_keys import card_kind_for_key
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.domains.agents.registry.semantic_field_inventory import (
    SemanticField,
    manifest_fields,
    unknown_annotations,
)
from src.domains.agents.registry.value_contracts import (
    SemanticContractError,
    accepted_value_types,
    semantic_role_from_value,
)
from src.domains.agents.semantic.card_entities import CARD_ENTITIES
from src.domains.agents.semantic.expansion_service import get_expansion_service
from src.domains.agents.semantic.manifest_semantics import parameter_semantic_leaves
from src.domains.agents.semantic.semantic_type import is_semantic_pivot
from src.domains.agents.semantic.source_grounding import (
    card_field_path,
    card_held_types,
    output_meaning,
    output_relation,
    role_value_types,
)
from src.domains.agents.semantic.type_registry import TypeRegistry

_INDEX = re.compile(r"\[\d+\]")

# Internal orchestration values are not a user-facing functional domain.
INTERNAL_SOURCE_DOMAINS = frozenset({"agents"})


def registry_reference_errors(
    registry: TypeRegistry,
    domains: Collection[str],
    tool_names: Collection[str] | None = None,
) -> list[str]:
    """Check the declaration universe, never treating an unoffered tool as nonexistent.

    Startup passes no tool-name universe: optional declarations can be inactive.
    The independent all-family CI census supplies the complete native universe.
    """
    errors = registry.validate_hierarchy()
    valid_domains = set(domains) | INTERNAL_SOURCE_DOMAINS
    for definition in registry.get_all():
        errors.extend(
            f"Type '{definition.name}' references unknown source domain '{domain}'"
            for domain in definition.source_domains
            if domain not in valid_domains
        )
        if tool_names is not None:
            errors.extend(
                f"Type '{definition.name}' references unknown tool '{tool}'"
                for tool in definition.used_in_tools
                if tool not in tool_names
            )
    return errors


def role_relation_errors(registry: TypeRegistry, rows: Iterable[SemanticField]) -> list[str]:
    """Every type a consumer's role accepts must be held by some card entity.

    ADR-335 amendment 2026-12-06: a producer field carries no role, its relation is
    derived from the ontology. A role accepting a type no card entity reaches would
    refuse every source chained for that type; it is refused at boot instead of
    failing turn after turn.
    """
    fields = tuple(rows)
    errors = unknown_annotations(fields, {item.name for item in registry.get_all()})
    held = card_held_types(registry)
    for row in fields:
        role = semantic_role_from_value(row.field.contract.get("x-semantic-role"))
        if role is None:
            continue
        errors.extend(
            f"{row.key}: no card entity holds a '{value_type}' value"
            for value_type in sorted(accepted_value_types(role, row.field.semantic_type))
            if value_type not in held
        )
    return sorted(set(errors))


def card_meaning_errors(registry: TypeRegistry, manifests: Iterable[ToolManifest]) -> list[str]:
    """Every typed field of a card means what its card's entity relates (ADR-335, 2026-12-06).

    A field its entity does not relate has no meaning: a role-bearing consumer would
    refuse it turn after turn while the planner is offered it. A card root typed by a
    class (``events``: ``CalendarEvent``) must name the entity of its own cards.

    Args:
        registry: The loaded ontology.
        manifests: The native manifests mounted.

    Returns:
        One sorted line per field without meaning or root of another class.
    """
    errors: set[str] = set()
    for manifest in manifests:
        for output in manifest.outputs:
            semantic = output.semantic_type
            if not semantic or not is_semantic_pivot(semantic):
                continue
            root_kind = card_kind_for_key(output.path)
            if root_kind is not None:
                declared = CARD_ENTITIES.get(root_kind)
                definition = registry.get(semantic)
                is_class = definition is not None and bool(definition.properties)
                if declared is not None and is_class and semantic != declared.entity:
                    errors.add(
                        f"{manifest.name}:{output.path}: typed '{semantic}' while its cards are "
                        f"'{declared.entity}'"
                    )
                continue
            if card_field_path(output) is not None and output_relation(output, registry) is None:
                errors.add(
                    f"{manifest.name}:{output.path}: the entity of its card relates no "
                    f"'{semantic}' (declare the relation in the ontology, or type the field Text)"
                )
    return sorted(errors)


def meaning_completeness_errors(
    registry: TypeRegistry, manifests: Iterable[ToolManifest]
) -> list[str]:
    """Every value a role may take means something, whatever path carries it (ADR-335).

    A role-bearing consumer refuses a chained value whose meaning the ontology does
    not give: an output of a type some role accepts must therefore have one (a card
    field by its entity, a copy by its class-typed container, a result field by the
    tool's ``result_class``), or every chain from it would be refused. A card field a
    role may take must mean the same in every manifest declaring it, or a card of an
    earlier turn (``$context``) would be judged by whichever declaration came first.
    An array of such values declares its element (``path[]``): an array without an
    element shape never supplies a scalar, so its values could never be chained.

    Args:
        registry: The loaded ontology.
        manifests: The native manifests mounted.

    Returns:
        One sorted line per output without meaning, array without its element,
        ambiguous card field or unknown result class.
    """
    native = list(manifests)
    role_types = role_value_types(native)
    errors: set[str] = set()
    card_types: dict[str, set[str]] = {}
    for manifest in native:
        if manifest.result_class and not _is_entity(registry, manifest.result_class):
            errors.add(f"{manifest.name}: result_class '{manifest.result_class}' is no class")
        declared = {output.path for output in manifest.outputs}
        for output in manifest.outputs:
            if output.semantic_type not in role_types:
                continue
            if output.type == "array" and f"{output.path}[]" not in declared:
                errors.add(
                    f"{manifest.name}:{output.path}: a role takes its '{output.semantic_type}' "
                    f"items, and only a declared element ('{output.path}[]', a string) can "
                    "be chained into one"
                )
            if card_field_path(output) is not None:
                path = _INDEX.sub("[]", output.path)
                card_types.setdefault(path, set()).add(output.semantic_type or "")
            if output_meaning(manifest, output, registry) is None:
                errors.add(
                    f"{manifest.name}:{output.path}: a role takes '{output.semantic_type}' "
                    "values, and the ontology gives this output no meaning (type its "
                    "container with its class, or declare the tool's result_class)"
                )
    for path, types in card_types.items():
        if len(types) > 1:
            errors.add(f"{path}: one card field declared as {sorted(types)}")
    return sorted(errors)


def role_coverage_errors(manifests: Iterable[ToolManifest]) -> list[str]:
    """A value some role judges is judged wherever a parameter takes it (ADR-335, 2026-12-06).

    A type is judged once a role accepts it: a destination, an address book entry, a
    mail recipient. A parameter taking that type without the role would take any
    chained value, a person's name included, where its siblings refuse it, and nothing
    would say so. The roles declared are the only list: a new family extends the
    obligation by itself. An item of a list is judged with its list, by the role of the
    parameter holding it (native roles sit on root parameters).

    Args:
        manifests: The manifests mounted; MCP consumers are put to no proof.

    Returns:
        One sorted line per parameter taking a judged type without its role.
    """
    native = [manifest for manifest in manifests if manifest.mcp_origin is None]
    judged = role_value_types(native)
    errors: set[str] = set()
    for manifest in native:
        for parameter in manifest.parameters:
            role = parameter.semantic_role
            covered = accepted_value_types(role, parameter.semantic_type) if role else frozenset()
            for leaf in parameter_semantic_leaves(parameter):
                kind = leaf.parameter.semantic_type
                if kind in judged and kind not in covered:
                    errors.add(
                        f"{manifest.name}.{leaf.path}: takes '{kind}' values a role judges "
                        "elsewhere, without that role"
                    )
    return sorted(errors)


def _is_entity(registry: TypeRegistry, type_name: str) -> bool:
    definition = registry.get(type_name)
    return definition is not None and bool(definition.properties)


def assert_loaded_semantic_contracts(manifests: Iterable[ToolManifest]) -> None:
    """Refuse broken closed declarations once the startup catalogue is available."""
    registry = get_expansion_service().registry
    native = [manifest for manifest in manifests if manifest.mcp_origin is None]
    try:
        errors = registry_reference_errors(registry, DOMAIN_REGISTRY)
        errors.extend(role_relation_errors(registry, manifest_fields(native)))
        errors.extend(card_meaning_errors(registry, native))
        errors.extend(meaning_completeness_errors(registry, native))
        errors.extend(role_coverage_errors(native))
    except SemanticContractError as error:
        raise AssertionError(f"Malformed semantic contract: {error}") from error
    if errors:
        raise AssertionError("; ".join(errors))
