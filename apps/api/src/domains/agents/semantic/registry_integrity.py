"""Closed ontology references and exact role relations, shared by startup and CI."""

from collections.abc import Collection, Iterable

from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.domains.agents.registry.semantic_field_inventory import (
    SemanticField,
    manifest_fields,
    unknown_annotations,
)
from src.domains.agents.registry.value_contracts import (
    SemanticContractError,
    SemanticFieldRole,
    semantic_role_from_value,
)
from src.domains.agents.semantic.expansion_service import get_expansion_service
from src.domains.agents.semantic.type_registry import TypeRegistry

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


def _pair_error(
    registry: TypeRegistry,
    role: SemanticFieldRole,
    entity: str,
    predicate: str,
    accepted: set[str],
) -> str | None:
    if role.entity_types and entity not in role.entity_types:
        return "entity outside declared role types"
    if role.predicates and predicate not in role.predicates:
        return "predicate outside declared role predicates"
    definition = registry.get(entity)
    if definition is None:
        return "unknown role entity"
    target = definition.properties.get(predicate)
    if target is None:
        return "unknown entity property"
    if accepted and target not in accepted:
        return "entity property range outside accepted field types"
    return None


def role_relation_errors(registry: TypeRegistry, rows: Iterable[SemanticField]) -> list[str]:
    """Validate logical entity properties, independently of their payload field spelling."""
    fields = tuple(rows)
    errors = unknown_annotations(fields, {item.name for item in registry.get_all()})
    for row in fields:
        role = semantic_role_from_value(row.field.contract.get("x-semantic-role"))
        if role is None:
            continue
        accepted = set(role.accepted_types)
        if row.field.semantic_type:
            accepted.add(row.field.semantic_type)
        pairs = role.entity_predicates or tuple(
            (entity, predicate) for entity in role.entity_types for predicate in role.predicates
        )
        for entity, predicate in pairs:
            error = _pair_error(registry, role, entity, predicate, accepted)
            if error is not None:
                errors.append(f"{row.key}: {entity}.{predicate}: {error}")
    return sorted(set(errors))


def assert_loaded_semantic_contracts(manifests: Iterable[ToolManifest]) -> None:
    """Refuse broken closed declarations once the startup catalogue is available."""
    registry = get_expansion_service().registry
    native = [manifest for manifest in manifests if manifest.mcp_origin is None]
    try:
        errors = registry_reference_errors(registry, DOMAIN_REGISTRY)
        errors.extend(role_relation_errors(registry, manifest_fields(native)))
    except SemanticContractError as error:
        raise AssertionError(f"Malformed semantic contract: {error}") from error
    if errors:
        raise AssertionError("; ".join(errors))
