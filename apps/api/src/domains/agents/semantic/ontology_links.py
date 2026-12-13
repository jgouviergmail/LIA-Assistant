"""The relations the ontology establishes between an entity and the values it holds.

ADR-335 amendment 2026-12-06: the meaning of a value read from an entity is the
chain of ontology properties leading from that entity to the value's declared type,
composed through nested classes — a contact has no « city » property, it has a
postal address, which holds a locality. Nothing is inferred from a field's name and
no value type stands in for another: a relation ends exactly on the declared type
(ADR-233: no subsumption, no similarity).
"""

from collections.abc import Iterator
from dataclasses import dataclass

from src.core.constants import ONTOLOGY_PRIMITIVE_RANGES, ONTOLOGY_RELATION_MAX_DEPTH
from src.domains.agents.semantic.core_types import load_core_types
from src.domains.agents.semantic.type_registry import TypeRegistry, get_registry


@dataclass(frozen=True)
class RelationPath:
    """One chain of ontology properties from an entity to a value type.

    Attributes:
        entity: The entity the chain starts from (``Contact``).
        predicates: The properties composed, in order (``address``, ``addressLocality``).
        value_type: The type the chain ends on (``locality``).
    """

    entity: str
    predicates: tuple[str, ...]
    value_type: str

    @property
    def predicate(self) -> str:
        """The chain as one dotted predicate (``address.addressLocality``)."""
        return ".".join(self.predicates)


def loaded_ontology() -> TypeRegistry:
    """The process ontology, loaded on first use — the one every semantic reader shares."""
    registry = get_registry()
    if not len(registry):
        load_core_types(registry)
    return registry


def _walk(
    registry: TypeRegistry, owner: str, trail: tuple[str, ...], seen: frozenset[str]
) -> Iterator[tuple[tuple[str, ...], str]]:
    """Yield every (property chain, range) reachable from ``owner``, cycle-safe and bounded."""
    definition = registry.get(owner)
    if definition is None or len(trail) >= ONTOLOGY_RELATION_MAX_DEPTH:
        return
    for name, range_name in definition.properties.items():
        if range_name in ONTOLOGY_PRIMITIVE_RANGES:
            continue
        chain = (*trail, name)
        yield chain, range_name
        if range_name not in seen:
            yield from _walk(registry, range_name, chain, seen | {range_name})


def relation_paths(
    registry: TypeRegistry, entity: str, value_type: str
) -> tuple[RelationPath, ...]:
    """Every relation leading from ``entity`` to a value of exactly ``value_type``.

    Args:
        registry: The ontology.
        entity: The entity the value was read from (``Contact``).
        value_type: The value's declared semantic type (``locality``).

    Returns:
        The relations, shortest first then alphabetical; empty when the ontology
        establishes none.
    """
    chains = {
        chain
        for chain, range_name in _walk(registry, entity, (), frozenset({entity}))
        if range_name == value_type
    }
    return tuple(
        RelationPath(entity, chain, value_type)
        for chain in sorted(chains, key=lambda chain: (len(chain), chain))
    )


def reachable_value_types(registry: TypeRegistry, entity: str) -> frozenset[str]:
    """Every ontology type an entity holds a value of, directly or through nested classes.

    Args:
        registry: The ontology.
        entity: The entity (``Contact``).

    Returns:
        The reachable types; empty for an entity the ontology does not know.
    """
    return frozenset(
        range_name for _, range_name in _walk(registry, entity, (), frozenset({entity}))
    )
