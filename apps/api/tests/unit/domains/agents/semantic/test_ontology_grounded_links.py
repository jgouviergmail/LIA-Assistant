"""Every realistic source chained into a situated consumer, through the real guard.

ADR-335 amendment 2026-12-06: a chained card field is admitted when the ontology
relates the card's entity to the field's declared type and the consumer's role
accepts that type. Before it, the morning weather routine was refused on
« my position's full address » and « my brother's city » although the ontology
knew both relations; an event's free label stays refused by meaning, and since
every card kind has its entity a weather report's locality is a place's.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from langchain_core.runnables import RunnableConfig

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import get_events_catalogue_manifest
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.places.catalogue_manifests import (
    get_current_location_catalogue_manifest,
    get_places_catalogue_manifest,
)
from src.domains.agents.semantic.param_guard import SemanticParamViolation
from src.domains.agents.semantic.plan_proof_scope import ProofWindow, record_registry_proofs
from src.domains.agents.semantic.proof_state import ProofClock
from src.domains.agents.semantic.reference_bindings import config_with_resolved_bindings
from src.domains.agents.semantic.source_freshness import selected_source_violation
from src.domains.agents.semantic.value_bindings import binding_scope_from_config
from src.domains.agents.weather.catalogue_manifests import (
    get_current_weather_catalogue_manifest,
    get_weather_forecast_catalogue_manifest,
)

pytestmark = pytest.mark.unit

ACCOUNT = "grounded-account"
NOW = datetime.now(UTC).isoformat()
MANIFESTS = [
    get_current_location_catalogue_manifest,
    get_contacts_catalogue_manifest,
    get_events_catalogue_manifest,
    get_places_catalogue_manifest,
    get_current_weather_catalogue_manifest,
    get_weather_forecast_catalogue_manifest,
]
CONTACT: dict[str, object] = {
    "names": [{"displayName": "Brother"}],
    "addresses": [{"formattedValue": "2 Kin Rd, Kin Town", "city": "Kin Town"}],
}
SOURCES: dict[str, tuple[str, str, str, dict[str, object]]] = {
    "position": (
        "get_current_location_tool",
        "LOCATION",
        "locations",
        {
            "formatted_address": "1 Sample St, Sample City",
            "locality": "Sample City",
        },
    ),
    "contact": ("get_contacts_tool", "CONTACT", "contacts", CONTACT),
    "event": (
        "get_events_tool",
        "EVENT",
        "events",
        {
            "summary": "Meeting",
            "location": "Room 2",
            "where": "3 Venue Ave, Event City",
        },
    ),
    "place": (
        "get_places_tool",
        "PLACE",
        "places",
        {
            "name": "Some Museum",
            "address": "4 Museum Sq, Place City",
        },
    ),
    "weather": (
        "get_current_weather_tool",
        "WEATHER",
        "weathers",
        {
            "location": {"name": "Weather City", "country": "XX"},
        },
    ),
}


@contextmanager
def _offered() -> Iterator[None]:
    token = request_tool_manifests_ctx.set(MANIFESTS)
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _card(
    source: str, *, account: str = ACCOUNT
) -> tuple[str, dict[str, object], dict[str, dict[str, object]]]:
    tool, kind, _, payload = SOURCES[source]
    card_id = f"{kind.lower()}_grounded"
    card: dict[str, object] = {
        "id": card_id,
        "type": kind,
        "payload": payload,
        "meta": {"tool_name": tool, "source": "fixture", "timestamp": NOW},
    }
    clock = ProofClock(valid_after=None, revision=None, active=0, proofs={})
    window = ProofWindow(clock, account, source_tool=tool)
    window.begin_read()
    record_registry_proofs(window, {card_id: card}, result={"success": True})
    return card_id, card, clock["proofs"]


def _verdict(
    source: str,
    field: str,
    value: str,
    consumer: str = "get_current_weather_tool",
    *,
    proof_account: str = ACCOUNT,
) -> SemanticParamViolation | None:
    card_id, card, proofs = _card(source, account=proof_account)
    _, _, key, payload = SOURCES[source]
    config: RunnableConfig = {
        "metadata": {"user_id": ACCOUNT},
        "configurable": {"semantic_registry_proofs": proofs},
    }
    bound = config_with_resolved_bindings(
        config,
        tool_name=consumer,
        original_arguments={"location": f"$steps.read.{key}[0].{field}"},
        resolved_arguments={"location": value},
        completed_steps={"read": {key: [{**payload, "_registry_id": card_id}]}},
        context={},
        registry={card_id: card},
    )
    return selected_source_violation(
        consumer, {"location": value}, bound, binding_scope_from_config(bound)
    )


@pytest.mark.parametrize("consumer", ["get_current_weather_tool", "get_weather_forecast_tool"])
@pytest.mark.parametrize(
    ("source", "field", "value"),
    [
        ("position", "formatted_address", "1 Sample St, Sample City"),
        ("position", "locality", "Sample City"),
        ("contact", "addresses[0].formattedValue", "2 Kin Rd, Kin Town"),
        ("contact", "addresses[0].city", "Kin Town"),
        # The event's place on every calendar: its address here, its label elsewhere.
        ("event", "where", "3 Venue Ave, Event City"),
        ("place", "address", "4 Museum Sq, Place City"),
        # A weather report is OF a place: its locality is that place's.
        ("weather", "location.name", "Weather City"),
    ],
)
def test_a_field_the_ontology_relates_is_admitted(
    consumer: str, source: str, field: str, value: str
) -> None:
    with _offered():
        assert _verdict(source, field, value, consumer) is None


@pytest.mark.parametrize(
    ("source", "field", "value"),
    [
        ("contact", "names[0].displayName", "Brother"),
        ("event", "location", "Room 2"),
        ("place", "name", "Some Museum"),
    ],
)
def test_a_field_the_ontology_does_not_relate_is_refused_for_its_meaning(
    source: str, field: str, value: str
) -> None:
    with _offered():
        violation = _verdict(source, field, value)
    assert violation is not None
    assert violation.value_kind == "unrelated_source"
    assert "is not a place or locality of the entity read" in violation.llm_message()


def test_a_related_field_read_for_another_account_is_refused_for_its_proof() -> None:
    with _offered():
        violation = _verdict(
            "position", "formatted_address", "1 Sample St, Sample City", proof_account="other"
        )
    assert violation is not None
    assert violation.value_kind == "unproven_source"


def test_nothing_is_observed_when_no_offered_consumer_could_take_it() -> None:
    """An observation nobody can consume would only grow the turn's state."""
    from src.domains.agents.semantic.registry_value_bindings import registry_source_observations

    card_id, card, proofs = _card("contact")
    token = request_tool_manifests_ctx.set([get_contacts_catalogue_manifest])
    try:
        assert registry_source_observations({card_id: card}, ACCOUNT, proofs=proofs) == {}
    finally:
        request_tool_manifests_ctx.reset(token)
    with _offered():
        observed = registry_source_observations({card_id: card}, ACCOUNT, proofs=proofs)
    assert {source.semantic_type for source in observed.values()} == {
        "physical_address",
        "locality",
    }
    assert {source.predicate for source in observed.values()} == {
        "address.formatted",
        "address.addressLocality",
    }
