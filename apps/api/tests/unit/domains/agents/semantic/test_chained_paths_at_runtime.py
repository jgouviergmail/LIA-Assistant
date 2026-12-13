"""At execution, a chained value is judged by its meaning whatever path it is read through.

ADR-335 amendment 2026-12-06. Before, the guard judged a value only when the runtime
selected a card a step of the turn had read: a structured copy (``route.destination``),
a card of an earlier turn (``$context.contacts[0].x`` and its sister forms), a registry
item by position (``items[0].x``) and a FOR_EACH item (``$item.x``, replaced by its
value before the guard saw it) all reached a role-bearing parameter unjudged. Each
path is now judged, through the real executor seams: the plan's config, the binding
config, the FOR_EACH expansion and the guard.
"""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from langchain_core.runnables import RunnableConfig

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import get_events_catalogue_manifest
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.orchestration.dependency_graph import DependencyGraph
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.routes.catalogue_manifests import get_route_catalogue_manifest
from src.domains.agents.semantic.param_guard import VALUE_KIND_UNRELATED_SOURCE
from src.domains.agents.semantic.param_guard import VALUE_KIND_UNRELATED_SOURCE as UNRELATED
from src.domains.agents.semantic.plan_proof_scope import (
    ProofWindow,
    plan_proof_config,
    record_registry_proofs,
)
from src.domains.agents.semantic.proof_state import ProofClock
from src.domains.agents.semantic.reference_bindings import config_with_resolved_bindings
from src.domains.agents.semantic.source_freshness import selected_source_violation
from src.domains.agents.semantic.value_bindings import binding_scope_from_config
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest

pytestmark = pytest.mark.unit

ACCOUNT = "runtime-paths-account"
WEATHER = get_current_weather_catalogue_manifest.name
VENUE = replace(
    get_route_catalogue_manifest,
    name="get_venue_fixture_tool",
    outputs=[
        OutputFieldSchema(path="venue", type="object", description="Venue"),
        OutputFieldSchema(
            path="venue.address",
            type="string",
            description="Address",
            semantic_type="physical_address",
        ),
    ],
)
OFFERED = [
    get_contacts_catalogue_manifest,
    get_events_catalogue_manifest,
    get_route_catalogue_manifest,
    get_current_weather_catalogue_manifest,
    VENUE,
]
CONTACT = {"name": "Brother", "addresses": [{"formattedValue": "2 Kin Rd", "city": "Kin Town"}]}


@pytest.fixture(autouse=True)
def _offered() -> Iterator[None]:
    token = request_tool_manifests_ctx.set(OFFERED)
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _guard(
    reference: str,
    value: object,
    *,
    completed_steps: dict[str, object] | None = None,
    context: dict[str, object] | None = None,
    registry: dict[str, object] | None = None,
    step_tools: dict[str, str] | None = None,
) -> str | None:
    """The guard's refusal kind on one chained location, through the executor's seams."""
    config = plan_proof_config({"metadata": {"user_id": ACCOUNT}}, step_tools=step_tools or {})
    bound = config_with_resolved_bindings(
        config,
        tool_name=WEATHER,
        original_arguments={"location": reference},
        resolved_arguments={"location": value},
        completed_steps=completed_steps or {},
        context=context or {},
        registry=registry or {},
    )
    violation = selected_source_violation(
        WEATHER, {"location": value}, bound, binding_scope_from_config(bound)
    )
    return None if violation is None else violation.value_kind


@pytest.mark.parametrize(
    ("tool", "reference", "kind"),
    [
        ("get_route_tool", "$steps.read.route.destination", None),
        (VENUE.name, "$steps.read.venue.address", VALUE_KIND_UNRELATED_SOURCE),
    ],
)
def test_a_structured_copy_is_judged_by_its_class(
    tool: str, reference: str, kind: str | None
) -> None:
    copy = {"route": {"destination": "3 Arrival St"}, "venue": {"address": "3 Arrival St"}}
    verdict = _guard(
        reference, "3 Arrival St", completed_steps={"read": copy}, step_tools={"read": tool}
    )
    assert verdict == kind


@pytest.mark.parametrize(
    ("reference", "value", "kind"),
    [
        ("$context.contacts[0].addresses[0].city", "Kin Town", None),
        ("contacts[0].addresses[0].formattedValue", "2 Kin Rd", None),
        ("$context.contacts[0].name", "Brother", VALUE_KIND_UNRELATED_SOURCE),
        ("context.contacts.0.name", "Brother", VALUE_KIND_UNRELATED_SOURCE),
    ],
)
def test_a_card_of_an_earlier_turn_is_judged_by_its_meaning(
    reference: str, value: str, kind: str | None
) -> None:
    assert _guard(reference, value, context={"contacts": [CONTACT]}) == kind


@pytest.mark.parametrize(
    ("reference", "value", "kind"),
    [
        ("items[0].addresses[0].city", "Kin Town", None),
        ("items[0].name", "Brother", VALUE_KIND_UNRELATED_SOURCE),
    ],
)
def test_a_registry_item_by_position_is_judged_by_its_card(
    reference: str, value: str, kind: str | None
) -> None:
    card = {
        "id": "contact_items",
        "type": "CONTACT",
        "payload": CONTACT,
        "meta": {"tool_name": "get_contacts_tool", "timestamp": datetime.now(UTC).isoformat()},
    }
    assert _guard(reference, value, registry={"contact_items": card}) == kind


def _expanded_location(written: str) -> tuple[ExecutionStep, dict[str, object], dict[str, object]]:
    """Expand a real FOR_EACH plan over one event card; the item step and its sources."""
    card_id = "event_for_each"
    event = {"summary": "Meeting", "location": "Room 2", "where": "3 Venue Ave"}
    card = {
        "id": card_id,
        "type": "EVENT",
        "payload": event,
        "meta": {"tool_name": "get_events_tool", "timestamp": datetime.now(UTC).isoformat()},
    }
    plan = ExecutionPlan(
        plan_id="for_each",
        user_id="u",
        steps=[
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name=get_events_catalogue_manifest.agent,
                tool_name="get_events_tool",
                parameters={},
            ),
            ExecutionStep(
                step_id="step_2",
                step_type=StepType.TOOL,
                agent_name=get_current_weather_catalogue_manifest.agent,
                tool_name=WEATHER,
                parameters={"location": written},
                depends_on=["step_1"],
                for_each="$steps.step_1.events",
            ),
        ],
    )
    completed: dict[str, object] = {"step_1": {"events": [{**event, "_registry_id": card_id}]}}
    steps, _ = DependencyGraph(plan).expand_for_each_steps(completed)
    item = next(step for step in steps if step.step_id != "step_1")
    return item, completed, {card_id: card}


@pytest.mark.parametrize(
    ("written", "kind"),
    [("$item.where", None), ("$item.location", VALUE_KIND_UNRELATED_SOURCE)],
)
def test_a_for_each_item_is_judged_as_the_card_it_reads(written: str, kind: str | None) -> None:
    item, completed, registry = _expanded_location(written)
    value = item.parameters["location"]
    assert item.binding_parameters["location"] == "$steps.step_1.events[0]" + written[5:]
    clock = ProofClock(valid_after=None, revision=None, active=0, proofs={})
    window = ProofWindow(clock, ACCOUNT, source_tool="get_events_tool")
    window.begin_read()
    record_registry_proofs(window, registry, result={"success": True})
    config: RunnableConfig = {
        "metadata": {"user_id": ACCOUNT},
        "configurable": {"semantic_registry_proofs": clock["proofs"]},
    }
    bound = config_with_resolved_bindings(
        config,
        tool_name=WEATHER,
        original_arguments=item.binding_parameters,
        resolved_arguments={"location": value},
        completed_steps=completed,
        context={},
        registry=registry,
    )
    violation = selected_source_violation(
        WEATHER, {"location": value}, bound, binding_scope_from_config(bound)
    )
    assert (None if violation is None else violation.value_kind) == kind


def test_a_plan_cannot_write_the_references_the_guard_reads() -> None:
    """The item references are private: a plan's JSON cannot forge a selection."""
    step = ExecutionStep.model_validate(
        {
            "step_id": "step_2",
            "step_type": "TOOL",
            "agent_name": "weather_agent",
            "tool_name": WEATHER,
            "parameters": {"location": "Room 2"},
            "_item_references": {"location": "$steps.step_1.events[0].where"},
        }
    )
    assert step.binding_parameters == {"location": "Room 2"}


EVENTS_READ = {"events": [{"summary": "Dentist", "location": "Room 2", "where": "3 Ave"}]}


@pytest.mark.parametrize(
    ("written", "value", "kind"),
    [
        ("Near ($steps.read.events[0].location), France", "Near (Room 2), France", UNRELATED),
        ("Near ($steps.read.events[0].where)", "Near (3 Ave)", None),
        ("Near $steps.read.events[0].location now", "Near (Room 2) now", UNRELATED),
        ("{{ steps.read.events[0].location }}, France", "Room 2, France", UNRELATED),
        ("{{ read.events[0].where }}", "3 Ave", None),
        ("$steps.read.events[*].location", "Room 2", UNRELATED),
    ],
)
def test_every_resolved_form_is_judged_at_execution(
    written: str, value: object, kind: str | None
) -> None:
    verdict = _guard(
        written,
        value,
        completed_steps={"read": EVENTS_READ},
        step_tools={"read": "get_events_tool"},
    )
    assert verdict == kind


def test_a_selector_into_an_array_parameter_is_judged_item_by_item() -> None:
    """A role-bearing ARRAY reads its items at ``places[0]``: the refused root covers them.

    (A scalar parameter handed a list is refused by the native admission's schema.)
    """
    array_role = replace(
        get_current_weather_catalogue_manifest.parameters[0],
        name="places",
        type="array",
        description="Places",
    )
    consumer = replace(
        get_current_weather_catalogue_manifest,
        name="get_many_fixture_tool",
        parameters=[array_role],
    )
    token = request_tool_manifests_ctx.set([*OFFERED, consumer])
    try:
        verdicts = []
        for written, value in (
            ("$steps.read.events[*].location", ["Room 2"]),
            ("$steps.read.events[*].where", ["3 Ave"]),
        ):
            config = plan_proof_config(
                {"metadata": {"user_id": ACCOUNT}}, step_tools={"read": "get_events_tool"}
            )
            bound = config_with_resolved_bindings(
                config,
                tool_name=consumer.name,
                original_arguments={"places": written},
                resolved_arguments={"places": value},
                completed_steps={"read": EVENTS_READ},
                context={},
                registry={},
            )
            violation = selected_source_violation(
                consumer.name, {"places": value}, bound, binding_scope_from_config(bound)
            )
            verdicts.append(None if violation is None else violation.value_kind)
    finally:
        request_tool_manifests_ctx.reset(token)
    assert verdicts == [UNRELATED, None]
