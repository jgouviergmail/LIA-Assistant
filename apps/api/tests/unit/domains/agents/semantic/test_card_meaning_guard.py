"""Every card kind is an entity, and every typed card field means what its entity relates.

ADR-335 amendment 2026-12-06. Measured on the whole catalogue (every gate open,
370 native manifests): 23 card kinds had no entity (16 of them with declared fields)
and 80 typed card field declarations no meaning — a weather report's locality, a
task's due date, a film's identifier.
A role-bearing consumer refused them all, whatever they held. The boot now
refuses a card kind without an entity (or a written reason) and a typed card
field its entity does not relate, so a future card or field cannot be added
without its meaning. Each guard is proven on a failing case: a guard that runs
for no case guards nothing.
"""

from dataclasses import replace
from types import MappingProxyType

import pytest

from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.registry import AgentRegistry
from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.semantic import card_entities
from src.domains.agents.semantic.card_entities import (
    CARD_ENTITIES,
    UNDECLARED_CARD_KINDS,
    assert_card_entities_complete,
)
from src.domains.agents.semantic.ontology_links import loaded_ontology
from src.domains.agents.semantic.registry_integrity import card_meaning_errors
from src.domains.agents.tasks.catalogue_manifests import get_tasks_catalogue_manifest

pytestmark = pytest.mark.unit


def test_every_native_card_kind_is_an_entity_and_only_dynamic_ones_are_not() -> None:
    assert (
        {kind for kind, declared in CARD_ENTITIES.items() if declared is None}
        == set(UNDECLARED_CARD_KINDS)
        == {RegistryItemType.MCP_RESULT, RegistryItemType.MCP_APP}
    )
    assert_card_entities_complete(loaded_ontology())


def test_a_card_kind_without_entity_or_reason_refuses_the_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        card_entities,
        "CARD_ENTITIES",
        MappingProxyType({**CARD_ENTITIES, RegistryItemType.TASK: None}),
    )
    with pytest.raises(RuntimeError, match="card kind 'TASK' has no entity"):
        assert_card_entities_complete(loaded_ontology())


def test_the_default_catalogue_has_no_card_field_without_meaning() -> None:
    """The whole catalogue, every gate open, is held by the boot step itself."""
    registry = AgentRegistry(checkpointer=None, store=None)
    initialize_catalogue(registry)
    native = [m for m in registry.list_tool_manifests() if m.mcp_origin is None]
    assert card_meaning_errors(loaded_ontology(), native) == []


def test_a_typed_card_field_its_entity_does_not_relate_refuses_the_boot() -> None:
    """A task card offering a field typed as a place: no task holds a place."""
    manifest = replace(
        get_tasks_catalogue_manifest,
        outputs=[
            OutputFieldSchema(
                path="tasks[].venue", type="string", description="Venue", semantic_type="locality"
            ),
            OutputFieldSchema(
                path="tasks[].title", type="string", description="Title", semantic_type="Text"
            ),
        ],
    )
    errors = card_meaning_errors(loaded_ontology(), [manifest])
    assert errors == [
        "get_tasks_tool:tasks[].venue: the entity of its card relates no 'locality' "
        "(declare the relation in the ontology, or type the field Text)"
    ]


def test_a_card_root_typed_by_another_class_refuses_the_boot() -> None:
    manifest = replace(
        get_tasks_catalogue_manifest,
        outputs=[
            OutputFieldSchema(
                path="tasks", type="array", description="Tasks", semantic_type="Contact"
            )
        ],
    )
    assert card_meaning_errors(loaded_ontology(), [manifest]) == [
        "get_tasks_tool:tasks: typed 'Contact' while its cards are 'Task'"
    ]


def test_an_array_of_values_a_role_takes_without_its_element_refuses_the_boot() -> None:
    """Measured on the real replay: bare addresses declared as a typed array only.

    An array without an element shape never supplies a scalar: its values could
    never be chained into the role that takes them (hint, check and guard alike).
    """
    from src.domains.agents.google_contacts.person_overview_manifest import (
        get_person_overview_catalogue_manifest as overview,
    )
    from src.domains.agents.semantic.registry_integrity import meaning_completeness_errors
    from src.domains.agents.weather.catalogue_manifests import (
        get_current_weather_catalogue_manifest as weather,
    )

    ontology = loaded_ontology()
    assert meaning_completeness_errors(ontology, [overview, weather]) == []
    without_element = replace(
        overview,
        outputs=[output for output in overview.outputs if output.path != "contact.addresses[]"],
    )
    errors = meaning_completeness_errors(ontology, [without_element, weather])
    assert [error.split(":")[1] for error in errors] == ["contact.addresses"]
