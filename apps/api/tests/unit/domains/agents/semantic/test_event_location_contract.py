"""A calendar's physical destination survives the actual result and planner roads."""

from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from prometheus_client import REGISTRY

from src.core.content_source import observe_content_source
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import get_events_catalogue_manifest
from src.domains.agents.data_registry.models import RegistryItem, RegistryItemType
from src.domains.agents.effects.invocation import invoke_authorized
from src.domains.agents.registry import agent_registry
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import AgentManifest
from src.domains.agents.semantic.argument_guard import guard_tool_arguments
from src.domains.agents.semantic.expansion_service import generate_jinja2_suggestions
from src.domains.agents.semantic.plan_proof_scope import (
    plan_proof_config,
    plan_proof_scope,
    record_registry_proofs,
)
from src.domains.agents.semantic.registry_value_bindings import config_with_registry_bindings
from src.domains.agents.semantic.source_grounding import output_relation
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest
from src.domains.connectors.clients.microsoft_calendar_client import MicrosoftCalendarClient
from src.domains.connectors.clients.normalizers.microsoft_calendar_normalizer import (
    normalize_graph_event,
)
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.connectors.oauth_bulk import scopes_for_connector
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from tests.helpers.connector_source_authority import install_connector_authority


class _EventOutput(ToolOutputMixin):
    tool_name = "get_events_tool"
    operation = "get"


@pytest.fixture(autouse=True)
def _native_catalogue(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = AgentRegistry()
    for manifest in (get_events_catalogue_manifest, get_current_weather_catalogue_manifest):
        registry.register_agent_manifest(
            AgentManifest(
                name=manifest.agent, description=manifest.description, tools=[manifest.name]
            )
        )
        registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)


@contextmanager
def _contracts() -> Iterator[None]:
    token = request_tool_manifests_ctx.set(
        [get_events_catalogue_manifest, get_current_weather_catalogue_manifest]
    )
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def test_weather_suggestions_use_the_qualified_leaf_and_never_the_free_label() -> None:
    with _contracts():
        hints = generate_jinja2_suggestions(
            "get_current_weather_tool",
            "location",
            ["meeting"],
            step_tool_mapping={"meeting": "get_events_tool"},
        )
    # ONE door for the event's place, filled on every calendar (ADR-335, decision 14).
    assert hints == ["$steps.meeting.events[0].where"]
    outputs = {output.path: output for output in get_events_catalogue_manifest.outputs}
    assert outputs["events[].location"].semantic_type == "Text"
    assert output_relation(outputs["events[].location"]) is None
    # A calendar's structured address is what ``where`` holds: not a door of its own.
    assert "events[].location_address" not in outputs
    place = output_relation(outputs["events[].where"])
    assert place is not None
    assert (place.entity, place.predicate) == ("CalendarEvent", "location.formatted")


def test_normalized_address_reaches_registry_and_structured_data_without_losing_label() -> None:
    event = normalize_graph_event(
        {
            "id": "meeting-2",
            "subject": "Work session",
            "location": {
                "displayName": "Room 2",
                "address": {"street": "12 rue de Metz", "city": "Nancy"},
            },
        }
    )
    output = _EventOutput().build_events_output(
        [event], user_timezone="UTC", locale="en", calendar_id="calendar-2"
    )
    item = next(iter(output.registry_updates.values()))
    assert item.payload["location"] == "Room 2"
    # The structured address becomes the event's place; the card says it once.
    assert item.payload["where"] == "Room 2, 12 rue de Metz, Nancy"
    assert "location_address" not in item.payload
    assert item.payload["calendar_id"] == "calendar-2"
    rows = output.structured_data["events"]
    assert isinstance(rows, list)
    assert rows[0]["where"] == item.payload["where"]
    text = compose_tool_message(output, tool_name="get_events_tool")
    assert "12 rue de Metz, Nancy" in text
    assert "Room 2" in text


@pytest.mark.parametrize(
    ("location", "place"),
    [
        ("Room 2", "Room 2"),
        ("https://meeting.example.invalid/2", None),
        ("12 rue de Metz, Nancy", "12 rue de Metz, Nancy"),
    ],
)
def test_unstructured_google_or_caldav_event_preserves_text_without_qualifying_it(
    location: str, place: str | None
) -> None:
    """Never a postal address by declaration; its place, as written, unless a link."""
    output = _EventOutput().build_events_output(
        [{"id": "meeting-2", "location": location}], user_timezone="UTC", locale="en"
    )
    item = next(iter(output.registry_updates.values()))
    assert item.payload["location"] == location
    assert "location_address" not in item.payload
    assert item.payload.get("where") == place


async def _read(monkeypatch: pytest.MonkeyPatch) -> tuple[RunnableConfig, dict[str, RegistryItem]]:
    owner, grant = uuid4(), uuid4()
    config = plan_proof_config({"metadata": {"user_id": str(owner)}})
    client = MicrosoftCalendarClient(
        owner,
        ConnectorCredentials(access_token="test-token", account_binding=str(grant)),
        DetachedConnectorService(),
    )
    row = Connector(
        user_id=owner,
        connector_type=ConnectorType.MICROSOFT_CALENDAR,
        status=ConnectorStatus.ACTIVE,
        scopes=list(scopes_for_connector(ConnectorType.MICROSOFT_CALENDAR)),
        oauth_grant_id=grant,
        credentials_encrypted="not-read-for-a-grant",
        preferences_encrypted=None,
    )
    install_connector_authority(monkeypatch, lambda: row)
    transport = AsyncMock(
        return_value={
            "id": "meeting-2",
            "location": {
                "displayName": "Room 2",
                "address": {"street": "12 rue de Metz", "city": "Nancy"},
            },
        }
    )
    monkeypatch.setattr(client, "_make_request", transport)

    async def read() -> UnifiedToolOutput:
        observe_content_source(client, client.connector_type.value, "calendar")
        event = await client.get_event("meeting-2", calendar_id="calendar-2")
        return _EventOutput().build_events_output([event], user_timezone="UTC", locale="en")

    try:
        with plan_proof_scope(config) as window:
            output = await invoke_authorized("get_events_tool", "read", read)
            record_registry_proofs(window, output.registry_updates, result=output)
        transport.assert_awaited_once()
    finally:
        await client.close()
    return config, output.registry_updates


def _runtime_meaning_refusals() -> float:
    """What the production alert reads: meaning refusals at execution (ADR-335)."""
    value = REGISTRY.get_sample_value("semantic_link_refusals_total", {"door": "runtime"})
    assert value is not None, "the alerted series must exist from boot (ADR-119)"
    return float(value)


@pytest.mark.parametrize(
    ("case", "kind"),
    [
        ("current", None),
        # The reading cannot vouch for the field: another account, an old proof.
        ("wrong-account", "unproven_source"),
        ("historical", "unproven_source"),
        # The field does not mean what the parameter accepts: counted at its door.
        ("wrong-entity", "unrelated_source"),
        ("free-label", "unrelated_source"),
    ],
)
async def test_the_selected_event_destination_is_checked_at_the_shared_consumer_guard(
    case: str,
    kind: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _contracts():
        config, registry = await _read(monkeypatch)
        item_id = next(iter(registry))
        if case == "wrong-account":
            config = {**config, "metadata": {"user_id": "another-owner"}}
        elif case == "wrong-entity":
            registry[item_id] = registry[item_id].model_copy(
                update={"type": RegistryItemType.CONTACT}
            )
        elif case == "historical":
            config = plan_proof_config({"metadata": {"user_id": "event-owner"}})
        path = "location" if case == "free-label" else "where"
        value = registry[item_id].payload[path]
        assert isinstance(value, str)
        config = config_with_registry_bindings(
            config,
            registry,
            "get_current_weather_tool",
            {"location": value},
            selected_sources={"location": f"$registry.{item_id}.{path}"},
        )
        refused_before = _runtime_meaning_refusals()
        violation = await guard_tool_arguments(
            "get_current_weather_tool",
            {"location": value},
            config,
            person_names=frozenset(),
            request=None,
            execution_mode="pipeline",
        )
        assert (None if violation is None else violation.value_kind) == kind
        assert _runtime_meaning_refusals() - refused_before == (kind == "unrelated_source")
