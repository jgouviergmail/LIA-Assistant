"""Whether a chained source field means what a consuming parameter accepts — one rule.

ADR-335 amendment 2026-12-06. A plan chains a producer's field into a consumer's
parameter by reference. When the parameter declares a role, the value is admitted
only when the ontology relates the field's owner to the field's declared type and
the role accepts that type. The owner of a card field is its card's entity; the
owner of a structured copy is its nearest class-typed container (``route``:
``Route``), else the class of the tool's whole result (``result_class``). A field
with no owner, or a path nobody declared, means nothing a role can accept. The
planner's linking hints, the dependency section, the pre-execution check and the
guard all read this module, so what is offered, what is checked before execution
and what is admitted cannot drift apart — whatever path the value takes.
"""

import re
from collections.abc import Iterable, Iterator

from src.domains.agents.data_registry.card_keys import card_kind_for_key
from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.registry.catalogue import OutputFieldSchema, ParameterSchema, ToolManifest
from src.domains.agents.registry.value_contracts import SemanticFieldRole, accepted_value_types
from src.domains.agents.semantic.card_entities import CARD_ENTITIES, card_entity
from src.domains.agents.semantic.ontology_links import (
    RelationPath,
    loaded_ontology,
    reachable_value_types,
    relation_paths,
)
from src.domains.agents.semantic.semantic_type import is_semantic_pivot
from src.domains.agents.semantic.type_registry import TypeRegistry

_INDEX = re.compile(r"\[\d+\]")


def card_field_path(output: OutputFieldSchema) -> tuple[RegistryItemType, tuple[str, ...]] | None:
    """The card kind an output describes and the field's path inside that card.

    An output describes a card when its root is the key that card kind is filed
    under: ``contacts[].addresses[].city`` is the ``addresses[]``/``city`` field of a
    CONTACT card. Any other output (a count, a structured copy) describes no card.

    Args:
        output: A manifest output.

    Returns:
        The card kind and the payload path parts, or None.
    """
    root, _, leaf = output.path.partition(".")
    if not root.endswith("[]") or not leaf:
        return None
    kind = card_kind_for_key(root.removesuffix("[]"))
    return (kind, tuple(leaf.split("."))) if kind is not None else None


def output_relation(
    output: OutputFieldSchema, registry: TypeRegistry | None = None
) -> RelationPath | None:
    """The ontology relation giving a card field its meaning, or None when there is none.

    Args:
        output: A manifest output.
        registry: The ontology; the process one by default.

    Returns:
        The shortest relation from the card's entity to the field's declared type,
        or None when the output describes no card, its type is generic content, the
        card kind has no entity or the ontology relates nothing.
    """
    located = card_field_path(output)
    value_type = output.semantic_type
    if located is None or not value_type or not is_semantic_pivot(value_type):
        return None
    entity = card_entity(located[0])
    if entity is None:
        return None
    paths = relation_paths(registry or loaded_ontology(), entity, value_type)
    return paths[0] if paths else None


def _is_class(registry: TypeRegistry, type_name: str) -> bool:
    definition = registry.get(type_name)
    return definition is not None and bool(definition.properties)


def _ancestors(path: str) -> Iterator[str]:
    """Each enclosing path, nearest first (``a[].b.c`` → ``a[].b``, ``a[]``, ``a``)."""
    current = path
    while True:
        if current.endswith("[]"):
            current = current[:-2]
        else:
            head, separator, _ = current.rpartition(".")
            if not separator:
                return
            current = head
        yield current


def owner_class(manifest: ToolManifest, path: str, registry: TypeRegistry) -> str | None:
    """The class whose property a non-card output is, or None.

    Args:
        manifest: The producer.
        path: The output's declared path (``route.destination``).
        registry: The ontology.

    Returns:
        The nearest enclosing output typed by a class (``route``: ``Route``), else the
        manifest's ``result_class`` (the class every root field of the result belongs
        to), else None.
    """
    typed = {output.path: output.semantic_type for output in manifest.outputs}
    for ancestor in _ancestors(path):
        candidate = typed.get(ancestor)
        if candidate and _is_class(registry, candidate):
            return candidate
    result = manifest.result_class
    return result if result and _is_class(registry, result) else None


def output_meaning(
    manifest: ToolManifest, output: OutputFieldSchema, registry: TypeRegistry | None = None
) -> RelationPath | None:
    """The relation giving any declared output its meaning, or None.

    Args:
        manifest: The producer declaring ``output``.
        output: A value output (a class-typed container is an annotation, no value).
        registry: The ontology; the process one by default.

    Returns:
        For a card field, the relation from its card's entity (``output_relation``);
        for any other field, the relation from its owner class; None when the type is
        generic content or a class, there is no owner, or the owner relates nothing.
    """
    ontology = registry or loaded_ontology()
    value_type = output.semantic_type
    if not value_type or not is_semantic_pivot(value_type) or _is_class(ontology, value_type):
        return None
    if card_field_path(output) is not None:
        return output_relation(output, ontology)
    owner = owner_class(manifest, output.path, ontology)
    paths = relation_paths(ontology, owner, value_type) if owner is not None else ()
    return paths[0] if paths else None


def chained_output_admitted(
    parameter: ParameterSchema, output: OutputFieldSchema, manifest: ToolManifest
) -> bool:
    """Whether ``output`` of ``manifest``, chained into ``parameter``, means what it accepts.

    A parameter without a role takes any value of a compatible shape. A role-bearing
    one takes a field only when the ontology gives the field a meaning and the role
    accepts its type — read freshness and account are the read proof's, not this rule's.

    Args:
        parameter: The consuming parameter (a root parameter or a nested leaf).
        output: The producer's output the reference reaches.
        manifest: The producer.

    Returns:
        True when the chain passes the meaning check.
    """
    role = parameter.semantic_role
    if role is None:
        return True
    meaning = output_meaning(manifest, output)
    return meaning is not None and meaning.value_type in accepted_value_types(
        role, parameter.semantic_type
    )


def declared_output(manifest: ToolManifest, field_path: str) -> OutputFieldSchema | None:
    """The output a concrete field path reads (``events[0].x`` → ``events[].x``), or None.

    Args:
        manifest: The producer.
        field_path: The path a reference reads in its step result.

    Returns:
        The declared output, or None when the manifest declares no such field.
    """
    declared = _INDEX.sub("[]", field_path)
    return next((output for output in manifest.outputs if output.path == declared), None)


def chained_field_admitted(
    parameter: ParameterSchema, manifest: ToolManifest, field_path: str
) -> bool:
    """The one rule on a concrete path a reference reads from ``manifest``'s result.

    A declared field is judged by ``chained_output_admitted``. A path the manifest
    does not declare has no declared type, so the ontology relates it to nothing:
    a role-bearing parameter refuses it, a card field or a structured copy alike.

    Args:
        parameter: The consuming parameter.
        manifest: The producer of the step the reference reads.
        field_path: The path after ``$steps.<step>.`` (``contacts[0].addresses[0].city``).

    Returns:
        True when the chain passes the meaning check.
    """
    output = declared_output(manifest, field_path)
    if output is None:
        return parameter.semantic_role is None
    return chained_output_admitted(parameter, output, manifest)


def card_path_admitted(
    parameter: ParameterSchema, key: str, field_path: str, manifests: Iterable[ToolManifest]
) -> bool:
    """The one rule on a field of a card read without its producer (``$context``, ``items``).

    A card of the conversation carries no producer: its field means what every
    manifest declaring that card path gives it, and nothing when none does.

    Args:
        parameter: The consuming parameter.
        key: The card key (``contacts``).
        field_path: The path inside one card (``addresses[0].city``).
        manifests: The manifests that may declare the card path.

    Returns:
        True when every declaration of that card field passes the meaning check.
    """
    if parameter.semantic_role is None:
        return True
    path = f"{key}[0].{field_path}"
    declarations = [
        (manifest, output)
        for manifest in manifests
        if (output := declared_output(manifest, path)) is not None
        and card_field_path(output) is not None
    ]
    return bool(declarations) and all(
        chained_output_admitted(parameter, output, manifest) for manifest, output in declarations
    )


def judged_role_parameters(
    manifests: Iterable[ToolManifest],
) -> Iterator[tuple[ToolManifest, ParameterSchema, SemanticFieldRole]]:
    """Every parameter whose chained values the guard judges by meaning, with its role.

    Native roles sit on root parameters only (``semantic_role_projection`` refuses a
    nested role it cannot publish) and the guard puts no MCP consumer to proof, so the
    root parameters of native manifests are the whole universe. The observation volume
    and the dependency examples both read it here.

    Args:
        manifests: The manifests offered.

    Yields:
        The manifest, the parameter and its role.
    """
    for manifest in manifests:
        if manifest.mcp_origin is not None:
            continue
        for parameter in manifest.parameters:
            if parameter.semantic_role is not None:
                yield manifest, parameter, parameter.semantic_role


def role_value_types(manifests: Iterable[ToolManifest]) -> frozenset[str]:
    """Every type a judged role-bearing parameter accepts: what an observation can serve.

    Args:
        manifests: The manifests offered.

    Returns:
        The accepted types; empty when no offered parameter declares a role.
    """
    return frozenset(
        value_type
        for _, parameter, role in judged_role_parameters(manifests)
        for value_type in accepted_value_types(role, parameter.semantic_type)
    )


def card_held_types(registry: TypeRegistry) -> frozenset[str]:
    """Every pivot type the ontology relates to the entity of some card kind.

    Generic content (``Text``) is left out, as ``output_relation`` leaves it out:
    a type a chained field can never be admitted for is held by no card here.

    Args:
        registry: The ontology.

    Returns:
        The union of the pivot types each card entity reaches.
    """
    entities = {declared.entity for declared in CARD_ENTITIES.values() if declared is not None}
    reached = frozenset().union(*(reachable_value_types(registry, entity) for entity in entities))
    return frozenset(value_type for value_type in reached if is_semantic_pivot(value_type))
