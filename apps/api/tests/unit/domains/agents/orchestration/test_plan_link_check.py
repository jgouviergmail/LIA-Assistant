"""A chained value the guard would refuse is caught before execution (ADR-335, ADR-346).

The planner writes references; the guard judges them by the ontology at run time.
In the pipeline a refused step is a lost answer, so the same rule is applied to the
plan first: the validator rejects it with the fields that would pass and the
planner is re-run, and the routing sends such a plan to that validator even when
it is single-domain and reads nothing else.
"""

import time
from collections.abc import Iterator
from dataclasses import replace
from uuid import uuid4

import pytest
from prometheus_client import REGISTRY

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import get_events_catalogue_manifest
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.google_contacts.person_overview_manifest import (
    get_person_overview_catalogue_manifest,
)
from src.domains.agents.models import create_initial_state
from src.domains.agents.nodes.routing import route_from_planner
from src.domains.agents.orchestration.plan_link_check import (
    unadmitted_link_rejection,
    unadmitted_links,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.semantic_validator import (
    PlanSemanticValidator,
    validator_lines,
)
from src.domains.agents.orchestration.validation_models import SemanticIssueType
from src.domains.agents.places.catalogue_manifests import get_current_location_catalogue_manifest
from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.routes.catalogue_manifests import get_route_catalogue_manifest
from src.domains.agents.tasks.catalogue_manifests import get_tasks_catalogue_manifest
from src.domains.agents.weather.catalogue_manifests import (
    get_current_weather_catalogue_manifest,
    get_weather_forecast_catalogue_manifest,
)

pytestmark = pytest.mark.unit


OFFERED = [
    get_current_location_catalogue_manifest,
    get_contacts_catalogue_manifest,
    get_tasks_catalogue_manifest,
    get_events_catalogue_manifest,
    get_route_catalogue_manifest,
    get_current_weather_catalogue_manifest,
    get_weather_forecast_catalogue_manifest,
]
AGENT_OF = {manifest.name: manifest.agent for manifest in OFFERED}
# An event's place: ONE field, filled on every calendar (ADR-335 amendment, decision 14).
EVENT_PLACE = ("$steps.step_1.events[0].where",)
ITEM_PLACE = ("$item.where",)


@pytest.fixture(autouse=True)
def _offered() -> Iterator[None]:
    token = request_tool_manifests_ctx.set(OFFERED)
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _plan(
    source_tool: str, location: object, consumer: str = "get_current_weather_tool"
) -> ExecutionPlan:
    return ExecutionPlan(
        plan_id="links",
        user_id="u",
        steps=[
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name=AGENT_OF[source_tool],
                tool_name=source_tool,
                parameters={},
            ),
            ExecutionStep(
                step_id="step_2",
                step_type=StepType.TOOL,
                agent_name=AGENT_OF[consumer],
                tool_name=consumer,
                parameters={"location": location},
                depends_on=["step_1"],
            ),
        ],
    )


@pytest.mark.parametrize(
    "reference",
    [
        "$steps.step_1.locations[0].formatted_address",
        "$steps.step_1.locations[0].locality",
        "{{ steps.step_1.locations[0].formatted_address }}",
    ],
)
def test_the_morning_chain_passes_before_execution(reference: str) -> None:
    assert unadmitted_links(_plan("get_current_location_tool", reference)) == ()


@pytest.mark.parametrize(
    "reference",
    ["$steps.step_1.events[0].location", "{{ steps.step_1.events[0].location }}"],
)
def test_an_event_free_label_is_caught_with_the_field_that_passes(reference: str) -> None:
    links = unadmitted_links(_plan("get_events_tool", reference))
    assert len(links) == 1
    assert (links[0].step_id, links[0].parameter_path, links[0].source) == (
        "step_2",
        "location",
        "step_1",
    )
    assert links[0].reference == "$steps.step_1.events[0].location"
    assert links[0].alternatives == EVENT_PLACE


def test_a_source_with_no_related_field_is_caught_without_an_alternative() -> None:
    """A task holds no place: its title is refused, and nothing of it can be offered."""
    links = unadmitted_links(_plan("get_tasks_tool", "$steps.step_1.tasks[0].title"))
    assert len(links) == 1 and links[0].alternatives == ()


def test_a_weather_reports_locality_is_a_place_of_its_entity() -> None:
    """Measured refused until every card kind had its entity: a report is OF a place."""
    plan = _plan(
        "get_current_weather_tool",
        "$steps.step_1.weathers[0].location.name",
        consumer="get_weather_forecast_tool",
    )
    assert unadmitted_links(plan) == ()


@pytest.mark.parametrize(
    ("source", "location", "alternatives"),
    [
        # « The weather at my brother's »: the contact's name is no place; its postal
        # address and city are. The guard refuses an undeclared card field (no
        # declared type, no relation, no observation), so the check does too.
        (
            "get_contacts_tool",
            "$steps.step_1.contacts[0].names[0].displayName",
            (
                "$steps.step_1.contacts[0].addresses[0].formattedValue",
                "$steps.step_1.contacts[0].addresses[0].city",
            ),
        ),
        ("get_events_tool", "$steps.step_1.events[0].not_a_field", EVENT_PLACE),
    ],
)
def test_an_undeclared_card_field_is_caught_as_the_guard_refuses_it(
    source: str, location: str, alternatives: tuple[str, ...]
) -> None:
    links = unadmitted_links(_plan(source, location))
    assert len(links) == 1
    assert links[0].alternatives == alternatives


@pytest.mark.parametrize(
    ("source", "location"),
    [
        # A copy means what its class-typed container relates: a route's destination.
        ("get_route_tool", "$steps.step_1.route.destination"),
        # A value the planner writes itself is no chain.
        ("get_events_tool", "Lyon, France"),
        # A reference to an unknown step belongs to the ghost-dependency rule.
        ("get_events_tool", "$steps.step_9.events[0].location"),
    ],
)
def test_what_means_a_place_or_is_no_chain_is_not_reported(source: str, location: str) -> None:
    assert unadmitted_links(_plan(source, location)) == ()


def _pre_execution_refusals() -> float:
    value = REGISTRY.get_sample_value("semantic_link_refusals_total", {"door": "pre_execution"})
    assert value is not None, "the series exists from boot (ADR-119)"
    return float(value)


def test_the_rejection_names_the_field_to_chain_and_is_routed_to_replan() -> None:
    caught_before = _pre_execution_refusals()
    rejection = unadmitted_link_rejection(
        _plan("get_events_tool", "$steps.step_1.events[0].location"), validator_lines(), time.time()
    )
    assert rejection is not None
    assert _pre_execution_refusals() - caught_before == 1
    assert not rejection.is_valid and not rejection.requires_clarification
    issue = rejection.issues[0]
    assert issue.issue_type == SemanticIssueType.WRONG_PARAMETERS
    assert "step_2.location <- $steps.step_1.events[0].location" in issue.description
    assert "chain instead: " + ", ".join(EVENT_PLACE) in issue.description
    assert issue.suggested_fix == validator_lines()["unadmitted_link_fix"]
    assert issue.user_facing is False


def test_a_source_without_alternative_is_said_so() -> None:
    rejection = unadmitted_link_rejection(
        _plan("get_tasks_tool", "$steps.step_1.tasks[0].title"), validator_lines(), time.time()
    )
    assert rejection is not None
    assert "no field of step_1 holds such a value" in rejection.issues[0].description


async def test_the_semantic_validator_rejects_before_any_model_call() -> None:
    validator = PlanSemanticValidator()
    result = await validator.validate(
        _plan("get_events_tool", "$steps.step_1.events[0].location"), "weather at my meeting"
    )
    assert not result.is_valid
    assert result.issues[0].issue_type == SemanticIssueType.WRONG_PARAMETERS


@pytest.mark.parametrize(
    ("location", "route"),
    [
        ("$steps.step_1.events[0].location", "approval_gate"),
        ("$steps.step_1.events[0].where", "task_orchestrator"),
        # A calendar's own structured address is what `where` holds: no door of its own.
        ("$steps.step_1.events[0].location_address", "approval_gate"),
    ],
)
def test_a_single_domain_plan_with_a_refused_chain_goes_to_validation(
    location: str, route: str
) -> None:
    state = create_initial_state(uuid4(), "session", "run")
    state["execution_plan"] = _plan("get_events_tool", location)
    assert route_from_planner(state) == route


@pytest.mark.parametrize(
    ("location", "admitted"),
    [
        # Every form the resolver reads a card of an earlier turn through.
        ("$context.contacts[0].addresses[0].city", True),
        ("{{ context.contacts[0].addresses[0].formattedValue }}", True),
        ("contacts[0].addresses[0].city", True),
        ("$context.contacts[0].name", False),
        ("$contexts.contacts.0.name", False),
        ("context.contacts[0].name", False),
        ("contacts[0].name", False),
    ],
)
def test_a_card_of_an_earlier_turn_is_judged_by_its_meaning(location: str, admitted: bool) -> None:
    links = unadmitted_links(_plan("get_contacts_tool", location))
    assert (links == ()) is admitted
    if not admitted:
        assert links[0].alternatives == (
            "$context.contacts[0].addresses[0].formattedValue",
            "$context.contacts[0].addresses[0].city",
        )


def _for_each_plan(location: str) -> ExecutionPlan:
    plan = _plan("get_events_tool", location)
    plan.steps[1].for_each = "$steps.step_1.events"
    return plan


def test_a_for_each_item_is_judged_and_answered_in_its_own_words() -> None:
    links = unadmitted_links(_for_each_plan("$item.location"))
    assert [(link.reference, link.alternatives) for link in links] == [
        ("$item.location", ITEM_PLACE)
    ]
    assert unadmitted_links(_for_each_plan("$item.where")) == ()


def test_a_calendar_s_structured_address_is_no_door_of_its_own() -> None:
    """Measured on the replay: a planner chained it, and the lunch whose calendar holds
    only a label had none. ``where`` holds it when it exists, and the label otherwise."""
    links = unadmitted_links(_plan("get_events_tool", "$steps.step_1.events[0].location_address"))
    assert [(link.reference, link.alternatives) for link in links] == [
        ("$steps.step_1.events[0].location_address", EVENT_PLACE)
    ]
    items = unadmitted_links(_for_each_plan("$item.location_address"))
    assert [(link.reference, link.alternatives) for link in items] == [
        ("$item.location_address", ITEM_PLACE)
    ]


def test_a_copy_whose_container_has_no_class_means_nothing() -> None:
    """A field typed as an address, in a container nothing types: whose address?"""
    venue = replace(
        get_route_catalogue_manifest,
        name="get_venue_fixture_tool",
        outputs=[
            OutputFieldSchema(path="venue", type="object", description="Venue"),
            OutputFieldSchema(
                path="venue.address",
                type="string",
                description="Venue address",
                semantic_type="physical_address",
            ),
        ],
    )
    AGENT_OF[venue.name] = venue.agent
    token = request_tool_manifests_ctx.set([*OFFERED, venue])
    try:
        links = unadmitted_links(_plan(venue.name, "$steps.step_1.venue.address"))
    finally:
        request_tool_manifests_ctx.reset(token)
    assert [(link.reference, link.alternatives) for link in links] == [
        ("$steps.step_1.venue.address", ())
    ]


@pytest.mark.parametrize(
    ("location", "refused"),
    [
        ("$steps.step_1.events[*].location", ("$steps.step_1.events[*].location",)),
        ("$steps.step_1.events[*].where", ()),
        (
            "$steps.step_1.events[?(@.summary=='Dentist')].location",
            ("$steps.step_1.events[?(@.summary=='Dentist')].location",),
        ),
        ("Near ($steps.step_1.events[0].location), France", ("$steps.step_1.events[0].location",)),
        ("Near ($steps.step_1.events[0].where)", ()),
        ("Near $steps.step_1.events[0].location tomorrow", ("$steps.step_1.events[0].location",)),
        ("{{ steps.step_1.events[0].location }}, France", ("$steps.step_1.events[0].location",)),
        ("{{ steps.step_1.events[0].where }}, France", ()),
        ("{{ step_1.events[0].where | upper }}", ()),
        (
            "{% for e in steps.step_1.events %}{{ e.location }}{% endfor %}",
            ("$steps.step_1.events[0].location",),
        ),
        (
            "$steps.step_1.events[0].where,$steps.step_1.events[0].location",
            ("$steps.step_1.events[0].location",),
        ),
    ],
)
def test_every_form_the_executor_resolves_is_judged(
    location: str, refused: tuple[str, ...]
) -> None:
    """A selector, a composed text, a template or a comma join reads a field: its meaning."""
    links = unadmitted_links(_plan("get_events_tool", location))
    assert tuple(link.reference for link in links) == refused
    for link in links:
        assert link.alternatives == EVENT_PLACE


def test_an_item_embedded_in_a_text_is_judged_in_its_own_words() -> None:
    links = unadmitted_links(_for_each_plan("Weather near $item.location"))
    assert [(link.reference, link.alternatives) for link in links] == [
        ("$item.location", ITEM_PLACE)
    ]
    assert unadmitted_links(_for_each_plan("Near $item.where, $item_index")) == ()


def test_a_reference_standing_for_an_array_is_judged_by_its_parameter() -> None:
    """Written, a reference is a text where an array will be: its root parameter judges it."""
    places = replace(
        get_current_weather_catalogue_manifest.parameters[0],
        name="location",
        type="array",
        description="Places",
    )
    consumer = replace(
        get_current_weather_catalogue_manifest, name="get_many_fixture_tool", parameters=[places]
    )
    AGENT_OF[consumer.name] = consumer.agent
    token = request_tool_manifests_ctx.set([*OFFERED, consumer])
    try:
        refused = unadmitted_links(
            _plan("get_events_tool", "$steps.step_1.events[*].location", consumer.name)
        )
        admitted = unadmitted_links(
            _plan("get_events_tool", "$steps.step_1.events[*].where", consumer.name)
        )
    finally:
        request_tool_manifests_ctx.reset(token)
    assert [link.reference for link in refused] == ["$steps.step_1.events[*].location"]
    assert admitted == ()


@pytest.mark.parametrize(
    ("parameters", "named"),
    [
        ({"location": ""}, True),
        ({}, True),
        ({"location": "Lyon"}, True),
        # The replay's second shape: the item's date read, its place left implicit.
        ({"location": "", "date": "$item.start.dateTime"}, True),
        ({"date": "$item.start.dateTime"}, True),
        # A place the request names, at each item's hour: the request's own value.
        ({"location": "Lyon", "date": "$item.start.dateTime"}, False),
        ({"location": "$item.where"}, False),
    ],
)
def test_a_for_each_step_reading_nothing_of_its_item_is_named(
    parameters: dict[str, object], named: bool
) -> None:
    """Measured on the real replay: ``location=""`` over the events, the person's position N times."""
    plan = _for_each_plan("")
    plan.steps[1].parameters = parameters
    plan.steps[1].tool_name = "get_weather_forecast_tool"
    links = unadmitted_links(plan)
    expected = [("step_2", "location", ITEM_PLACE, True)] if named else []
    assert [
        (link.step_id, link.parameter_path, link.alternatives, link.unread_item) for link in links
    ] == expected


def test_an_unread_item_is_said_with_the_item_field_to_chain() -> None:
    plan = _for_each_plan("")
    plan.steps[1].tool_name = "get_weather_forecast_tool"
    rejection = unadmitted_link_rejection(plan, validator_lines(), time.time())
    assert rejection is not None
    assert "takes one value for every step_1 item" in rejection.issues[0].description
    assert ", ".join(ITEM_PLACE) in rejection.issues[0].description


@pytest.mark.parametrize(
    ("location", "alternatives"),
    [
        ("$steps.step_1.contact.addresses[0]", None),
        (
            "$steps.step_1.contact.addresses[0].formattedValue",
            ("$steps.step_1.contact.addresses[0]",),
        ),
        ("$steps.step_1.contact.addresses[0].city", ("$steps.step_1.contact.addresses[0]",)),
    ],
)
def test_an_array_of_addresses_is_read_and_offered_item_by_item(
    location: str, alternatives: tuple[str, ...] | None
) -> None:
    """Measured on the real replay: the overview's bare addresses were refused with no hint."""
    AGENT_OF[get_person_overview_catalogue_manifest.name] = (
        get_person_overview_catalogue_manifest.agent
    )
    token = request_tool_manifests_ctx.set([*OFFERED, get_person_overview_catalogue_manifest])
    try:
        links = unadmitted_links(_plan(get_person_overview_catalogue_manifest.name, location))
    finally:
        request_tool_manifests_ctx.reset(token)
    expected = [] if alternatives is None else [(location, alternatives)]
    assert [(link.reference, link.alternatives) for link in links] == expected
