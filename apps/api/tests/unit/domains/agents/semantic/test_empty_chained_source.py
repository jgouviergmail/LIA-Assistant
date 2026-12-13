"""A chained source that holds no value is refused, unless the emptiness IS its meaning.

ADR-335 amendment 2026-12-06. Measured: an event with no qualified address,
chained into the weather location, resolved to ``None``; the guard admitted it and
the weather tool, for which an empty location means « the person's own position »,
answered with the weather at home for a question about the meeting — in silence.

A selected field holding nothing is now refused (``empty_source``), with one
exception that loses nothing: a card that always describes the person's own
position (the current-location reading, which itself falls back to home) leaves
the consumer free to resolve that same subject from an empty value. A value the
planner leaves empty on purpose is no chain and keeps its default.
"""

from collections.abc import Iterator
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
from src.domains.agents.registry import AgentRegistry
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.registry.value_contracts import ImplicitSubject
from src.domains.agents.semantic.card_entities import CARD_ENTITIES
from src.domains.agents.semantic.param_guard import (
    VALUE_KIND_EMPTY_SOURCE,
    VALUE_KIND_UNRELATED_SOURCE,
    SemanticParamViolation,
)
from src.domains.agents.semantic.plan_proof_scope import ProofWindow, record_registry_proofs
from src.domains.agents.semantic.proof_state import ProofClock
from src.domains.agents.semantic.reference_bindings import config_with_resolved_bindings
from src.domains.agents.semantic.source_freshness import selected_source_violation
from src.domains.agents.semantic.value_bindings import binding_scope_from_config
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest

pytestmark = pytest.mark.unit

ACCOUNT = "empty-source-account"
CONSUMER = "get_current_weather_tool"
CARDS: dict[str, tuple[str, str, str, dict[str, object]]] = {
    "position": (
        "get_current_location_tool",
        "LOCATION",
        "locations",
        {"formatted_address": "", "locality": None},
    ),
    "event": (
        "get_events_tool",
        "EVENT",
        "events",
        {"summary": "Meeting", "location": "Room 2", "where": None},
    ),
    "contact": (
        "get_contacts_tool",
        "CONTACT",
        "contacts",
        {"name": "Brother", "addresses": [{"formattedValue": "", "city": None}]},
    ),
    "place": ("get_places_tool", "PLACE", "places", {"name": "Museum", "address": ""}),
}


@pytest.fixture(autouse=True)
def _offered() -> Iterator[None]:
    token = request_tool_manifests_ctx.set(
        [
            get_current_location_catalogue_manifest,
            get_events_catalogue_manifest,
            get_contacts_catalogue_manifest,
            get_places_catalogue_manifest,
            get_current_weather_catalogue_manifest,
        ]
    )
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _verdict(card: str, field: str, value: object) -> SemanticParamViolation | None:
    """Chain ``field`` of a freshly read card into the weather location; the guard's verdict."""
    tool, kind, key, payload = CARDS[card]
    card_id = f"{kind.lower()}_empty"
    item: dict[str, object] = {
        "id": card_id,
        "type": kind,
        "payload": payload,
        "meta": {
            "tool_name": tool,
            "source": "fixture",
            "timestamp": datetime.now(UTC).isoformat(),
        },
    }
    clock = ProofClock(valid_after=None, revision=None, active=0, proofs={})
    window = ProofWindow(clock, ACCOUNT, source_tool=tool)
    window.begin_read()
    record_registry_proofs(window, {card_id: item}, result={"success": True})
    config: RunnableConfig = {
        "metadata": {"user_id": ACCOUNT},
        "configurable": {"semantic_registry_proofs": clock["proofs"]},
    }
    bound = config_with_resolved_bindings(
        config,
        tool_name=CONSUMER,
        original_arguments={"location": f"$steps.read.{key}[0].{field}"},
        resolved_arguments={"location": value},
        completed_steps={"read": {key: [{**payload, "_registry_id": card_id}]}},
        context={},
        registry={card_id: item},
    )
    return selected_source_violation(
        CONSUMER, {"location": value}, bound, binding_scope_from_config(bound)
    )


@pytest.mark.parametrize(
    ("card", "field", "value"),
    [
        ("event", "where", None),
        ("contact", "addresses[0].city", None),
        ("contact", "addresses[0].formattedValue", ""),
        ("place", "address", ""),
    ],
)
def test_a_chained_field_holding_nothing_is_refused_as_empty(
    card: str, field: str, value: object
) -> None:
    violation = _verdict(card, field, value)
    assert violation is not None
    assert violation.value_kind == VALUE_KIND_EMPTY_SOURCE
    assert "holds no value" in violation.llm_message()


def test_an_empty_free_label_is_refused_for_its_meaning_first() -> None:
    """A wrong field stays a wrong field when it happens to be empty."""
    violation = _verdict("event", "location", "")
    assert violation is not None
    assert violation.value_kind == VALUE_KIND_UNRELATED_SOURCE


@pytest.mark.parametrize(("field", "value"), [("locality", None), ("formatted_address", "")])
def test_the_own_position_left_empty_keeps_the_consumers_own_fallback(
    field: str, value: object
) -> None:
    """The current-location card IS the person's position: an empty field loses nothing."""
    assert _verdict("position", field, value) is None


def test_a_value_left_empty_on_purpose_is_no_chain() -> None:
    config: RunnableConfig = {"metadata": {"user_id": ACCOUNT}, "configurable": {}}
    scope = binding_scope_from_config(config)
    assert selected_source_violation(CONSUMER, {"location": ""}, config, scope) is None


def test_every_implicit_subject_is_both_described_by_a_card_and_meant_by_a_role() -> None:
    """A subject no card describes, or no role means, is a member nobody can use.

    The exception reads both sides: a role saying what its empty value stands for,
    a card kind saying it always describes that subject. A member missing either
    side is dead vocabulary, or an exception that can never apply.
    """
    registry = AgentRegistry(checkpointer=None, store=None)
    initialize_catalogue(registry)
    meant = {
        parameter.semantic_role.empty_means
        for manifest in registry.list_tool_manifests()
        for parameter in manifest.parameters
        if parameter.semantic_role is not None and parameter.semantic_role.empty_means
    }
    described = {entity.subject for entity in CARD_ENTITIES.values() if entity and entity.subject}
    assert set(ImplicitSubject) == meant == described
