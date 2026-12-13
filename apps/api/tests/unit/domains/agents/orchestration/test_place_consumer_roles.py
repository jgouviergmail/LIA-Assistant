"""Every consumer of a place judges a chained place by its meaning (ADR-335 amendment).

Owner decision (2026-12-06): the location role extends from the weather to every
parameter that takes a place — a route's ends and stops, a route matrix, a place search's
centre, an event's location, a contact's address. Measured on the real replay before the
change: two model families of three chained a meeting's free label into a route's
destination, unjudged; it reached the right place only because a venue search found it.
A chained value now means a place of the entity read, its ``where`` or its address, or is
refused before execution with the fields that pass.
"""

from collections.abc import Iterator
from typing import Any

import pytest

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import (
    create_event_catalogue_manifest,
    get_events_catalogue_manifest,
    update_event_catalogue_manifest,
)
from src.domains.agents.google_contacts.catalogue_manifests import (
    get_contacts_catalogue_manifest,
    update_contact_catalogue_manifest,
)
from src.domains.agents.orchestration.plan_link_check import unadmitted_links
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.places.catalogue_manifests import get_places_catalogue_manifest
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.consumer_roles import PLACE, PLACE_ITEM_ANNOTATIONS
from src.domains.agents.registry.value_contracts import semantic_role_dict, semantic_role_from_value
from src.domains.agents.routes.catalogue_manifests import (
    get_route_catalogue_manifest,
    get_route_matrix_catalogue_manifest,
)

pytestmark = pytest.mark.unit

OFFERED = [
    get_events_catalogue_manifest,
    get_contacts_catalogue_manifest,
    get_places_catalogue_manifest,
    get_route_catalogue_manifest,
    get_route_matrix_catalogue_manifest,
    create_event_catalogue_manifest,
    update_event_catalogue_manifest,
    update_contact_catalogue_manifest,
]
AGENT_OF = {manifest.name: manifest.agent for manifest in OFFERED}
# Each consumer leaf that takes ONE place, and the parameters it needs beside it.
SCALAR_PLACES = [
    (get_route_catalogue_manifest, "destination", {}),
    (get_route_catalogue_manifest, "origin", {"destination": "Paris"}),
    (get_places_catalogue_manifest, "location", {"query": "museum"}),
    (create_event_catalogue_manifest, "location", {"summary": "Visit"}),
    (update_event_catalogue_manifest, "location", {"event_id": "e1"}),
    (update_contact_catalogue_manifest, "address", {"resource_name": "people/c1"}),
]
EVENT_LABEL = "$steps.step_1.events[0].location"
EVENT_PLACE = "$steps.step_1.events[0].where"


@pytest.fixture(autouse=True)
def _offered() -> Iterator[None]:
    token = request_tool_manifests_ctx.set(OFFERED)
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _plan(
    source: ToolManifest, consumer: ToolManifest, parameters: dict[str, Any]
) -> ExecutionPlan:
    return ExecutionPlan(
        plan_id="places",
        user_id="u",
        steps=[
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name=source.agent,
                tool_name=source.name,
                parameters={},
            ),
            ExecutionStep(
                step_id="step_2",
                step_type=StepType.TOOL,
                agent_name=consumer.agent,
                tool_name=consumer.name,
                parameters=parameters,
                depends_on=["step_1"],
            ),
        ],
    )


def _links(
    source: ToolManifest, consumer: ToolManifest, parameters: dict[str, Any]
) -> list[tuple[str, str, tuple[str, ...]]]:
    return [
        (link.parameter_path, link.reference, link.alternatives)
        for link in unadmitted_links(_plan(source, consumer, parameters))
    ]


@pytest.mark.parametrize(
    ("consumer", "leaf", "beside"), SCALAR_PLACES, ids=lambda value: getattr(value, "name", value)
)
def test_a_meeting_s_free_label_is_refused_with_its_place_named(
    consumer: ToolManifest, leaf: str, beside: dict[str, Any]
) -> None:
    refused = _links(get_events_catalogue_manifest, consumer, {**beside, leaf: EVENT_LABEL})
    assert refused == [(leaf, EVENT_LABEL, (EVENT_PLACE,))]
    assert _links(get_events_catalogue_manifest, consumer, {**beside, leaf: EVENT_PLACE}) == []


@pytest.mark.parametrize(
    ("consumer", "leaf", "beside"), SCALAR_PLACES, ids=lambda value: getattr(value, "name", value)
)
def test_a_place_s_name_alone_is_refused_its_place_and_address_pass(
    consumer: ToolManifest, leaf: str, beside: dict[str, Any]
) -> None:
    """« Musée des Confluences, 86 Quai Perrache »: the event keeps the venue's name."""
    name = "$steps.step_1.places[0].name"
    refused = _links(get_places_catalogue_manifest, consumer, {**beside, leaf: name})
    assert refused == [
        (leaf, name, ("$steps.step_1.places[0].where", "$steps.step_1.places[0].address"))
    ]
    for field in ("where", "address"):
        chained = {**beside, leaf: f"$steps.step_1.places[0].{field}"}
        assert _links(get_places_catalogue_manifest, consumer, chained) == []


def test_a_contact_s_name_is_no_destination_its_address_is() -> None:
    name = "$steps.step_1.contacts[0].names[0].displayName"
    refused = _links(
        get_contacts_catalogue_manifest, get_route_catalogue_manifest, {"destination": name}
    )
    assert [(leaf, reference) for leaf, reference, _ in refused] == [("destination", name)]
    assert refused[0][2][0] == "$steps.step_1.contacts[0].addresses[0].formattedValue"


@pytest.mark.parametrize(
    ("parameter", "beside"),
    [("origins", {"destinations": ["Paris"]}), ("destinations", {"origins": ["Paris"]})],
)
def test_each_stop_of_a_matrix_is_judged_like_one_place(
    parameter: str, beside: dict[str, Any]
) -> None:
    matrix = get_route_matrix_catalogue_manifest
    refused = _links(get_events_catalogue_manifest, matrix, {**beside, parameter: [EVENT_LABEL]})
    assert [reference for _, reference, _ in refused] == [EVENT_LABEL]
    passing = {**beside, parameter: [EVENT_PLACE, "Lyon"]}
    assert _links(get_events_catalogue_manifest, matrix, passing) == []


@pytest.mark.parametrize(
    ("consumer", "parameter", "beside"),
    [
        (get_route_catalogue_manifest, "waypoints", {"destination": "Paris"}),
        (get_route_matrix_catalogue_manifest, "origins", {"destinations": ["Paris"]}),
    ],
)
def test_a_list_read_whole_is_judged_by_its_parameter(
    consumer: ToolManifest, parameter: str, beside: dict[str, Any]
) -> None:
    """« Via each of my meetings »: every label refused, every place admitted."""
    labels = {**beside, parameter: "$steps.step_1.events[*].location"}
    assert [ref for _, ref, _ in _links(get_events_catalogue_manifest, consumer, labels)] == [
        "$steps.step_1.events[*].location"
    ]
    places = {**beside, parameter: "$steps.step_1.events[*].where"}
    assert _links(get_events_catalogue_manifest, consumer, places) == []


@pytest.mark.parametrize(
    ("consumer", "leaf", "own_position"),
    [
        (get_route_catalogue_manifest, "origin", True),
        (get_places_catalogue_manifest, "location", True),
        (get_route_catalogue_manifest, "destination", False),
        (create_event_catalogue_manifest, "location", False),
        (update_event_catalogue_manifest, "location", False),
        (update_contact_catalogue_manifest, "address", False),
    ],
)
def test_the_role_published_says_what_an_empty_value_means(
    consumer: ToolManifest, leaf: str, own_position: bool
) -> None:
    """A route from « here », a search « near me »: the tool's own default, published."""
    parameter = next(item for item in consumer.parameters if item.name == leaf)
    assert parameter.semantic_role is not None
    published = semantic_role_dict(parameter.semantic_role)
    assert published["role"] == "location"
    assert published["accepted_types"] == ["physical_address", "locality"]
    assert (published.get("empty_means") == "own_position") is own_position


def test_a_list_item_says_the_same_role_as_one_place() -> None:
    """The item annotation is spelled as JSON for the schema: one meaning, held equal."""
    role = semantic_role_from_value(PLACE_ITEM_ANNOTATIONS["x-semantic-role"])
    assert role == PLACE
    assert PLACE_ITEM_ANNOTATIONS["x-semantic-type"] == "physical_address"


def test_a_literal_place_the_plan_writes_is_its_own() -> None:
    """« Itinéraire vers la tour Eiffel »: a written place is the request's, never judged."""
    assert (
        _links(
            get_events_catalogue_manifest,
            get_route_catalogue_manifest,
            {"destination": "Tour Eiffel"},
        )
        == []
    )
