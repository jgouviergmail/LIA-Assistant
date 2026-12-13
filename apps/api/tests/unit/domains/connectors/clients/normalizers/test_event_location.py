"""Where an event takes place: a structured address by declaration, else its label.

A free label is never projected as a physical address (``location_address``). It is,
with the address when there is one, what ``event_place`` names: the one text a
geocoder reads for the event (ADR-335 amendment 2026-12-06, owner directive: a free
entry naming a correct city must resolve).
"""

from copy import deepcopy
from uuid import uuid4

import pytest

from src.domains.connectors.clients.microsoft_calendar_client import MicrosoftCalendarClient
from src.domains.connectors.clients.normalizers.event_location import event_place
from src.domains.connectors.clients.normalizers.microsoft_calendar_normalizer import (
    normalize_graph_event,
)
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService


def _location(street: str = "12 rue de Metz") -> dict[str, object]:
    return {
        "displayName": "Meeting room",
        "address": {
            "street": street,
            "city": "Nancy",
            "postalCode": "54000",
            "countryOrRegion": "France",
        },
    }


def test_a_graph_physical_address_is_published_without_replacing_its_label() -> None:
    location = _location()
    event = {"id": "meeting-2", "location": location, "locations": [deepcopy(location)]}
    before = deepcopy(event)
    normalized = normalize_graph_event(event)
    assert normalized["location"] == "Meeting room"
    assert normalized.get("location_address") == "12 rue de Metz, 54000 Nancy, France"
    assert event == before


@pytest.mark.parametrize(
    "label", ["Room 2", "https://meet.example.invalid/room", "12 rue de Metz, Nancy", "Nancy", ""]
)
def test_a_free_label_does_not_invent_a_physical_address(label: str) -> None:
    normalized = normalize_graph_event({"id": "meeting", "location": {"displayName": label}})
    assert normalized["location"] == label
    assert "location_address" not in normalized


@pytest.mark.parametrize(
    "address",
    [
        None,
        {},
        "12 rue de Metz",
        {"street": "Room 2"},
        {"street": True, "city": "Nancy"},
        {"street": "https://meet.example.invalid", "city": "Nancy"},
    ],
)
def test_malformed_or_incomplete_address_never_becomes_destination(address: object) -> None:
    normalized = normalize_graph_event(
        {"id": "meeting", "location": {"displayName": "Room 2", "address": address}}
    )
    assert "location_address" not in normalized


@pytest.mark.parametrize(
    "second", [_location("14 rue de Metz"), {"displayName": "Another room"}, None, "Room 3"]
)
def test_two_plausible_or_unreadable_locations_do_not_choose_the_first(second: object) -> None:
    normalized = normalize_graph_event(
        {"id": "meeting", "location": _location(), "locations": [_location(), second]}
    )
    assert normalized["location"] == "Meeting room"
    assert "location_address" not in normalized


@pytest.mark.parametrize("location", [None, [], "Room 2", 7])
def test_malformed_primary_location_keeps_the_other_event_facts(location: object) -> None:
    normalized = normalize_graph_event({"id": "meeting", "subject": "Agenda", "location": location})
    assert normalized["id"] == "meeting"
    assert normalized["summary"] == "Agenda"
    assert normalized["location"] == ""
    assert "location_address" not in normalized


def test_one_structured_location_can_supply_the_missing_primary() -> None:
    normalized = normalize_graph_event({"id": "meeting", "locations": [_location()]})
    assert normalized["location"] == "Meeting room"
    assert normalized.get("location_address") == "12 rue de Metz, 54000 Nancy, France"


def test_two_rooms_at_one_explicit_address_still_have_one_physical_destination() -> None:
    other = {**_location(), "displayName": "Another room"}
    normalized = normalize_graph_event(
        {"id": "meeting", "location": _location(), "locations": [_location(), other]}
    )
    assert normalized.get("location_address") == "12 rue de Metz, 54000 Nancy, France"


@pytest.mark.parametrize("reading", ["get", "list", "window"])
async def test_the_real_graph_read_requests_all_locations_before_qualifying_one(
    monkeypatch: pytest.MonkeyPatch, reading: str
) -> None:
    client = MicrosoftCalendarClient(
        user_id=uuid4(),
        credentials=ConnectorCredentials(access_token="test-token"),
        connector_service=DetachedConnectorService(),
    )
    event: dict[str, object] = {
        "id": "meeting",
        "location": _location(),
        "locations": [_location(), _location("14 rue de Metz")],
    }

    async def request(method: str, endpoint: str, params: dict[str, object]) -> dict[str, object]:
        assert method == "GET"
        fields = params["$select"]
        assert isinstance(fields, str)
        selected = {name: value for name, value in event.items() if name in fields.split(",")}
        return selected if endpoint.endswith("/meeting") else {"value": [selected]}

    monkeypatch.setattr(client, "_make_request", request)
    try:
        if reading == "get":
            normalized = await client.get_event("meeting")
        elif reading == "list":
            normalized = (await client.list_events())["items"][0]
        else:
            normalized = (
                await client.list_events(
                    time_min="2026-11-29T00:00:00+00:00", time_max="2026-11-30T00:00:00+00:00"
                )
            )["items"][0]
        assert "location_address" not in normalized
    finally:
        await client.close()


@pytest.mark.parametrize(
    ("event", "place"),
    [
        # A structured address follows the room the label names: one text, both facts.
        (
            {"location": "Meeting room", "location_address": "12 rue de Metz, 54000 Nancy, France"},
            "Meeting room, 12 rue de Metz, 54000 Nancy, France",
        ),
        # A label that is the address itself is said once.
        (
            {"location": "12 rue de Metz, Nancy", "location_address": "12 rue de Metz, Nancy"},
            "12 rue de Metz, Nancy",
        ),
        # A link beside a structured address: the address alone.
        (
            {"location": "https://meet.example.invalid/x", "location_address": "12 rue de Metz"},
            "12 rue de Metz",
        ),
        # Without one, the label is the place as the person wrote it.
        ({"location": "  Brasserie Georges, Lyon  "}, "Brasserie Georges, Lyon"),
        ({"location": "Room 2"}, "Room 2"),
        # A place written on several lines (a venue picked in an address book) is one text.
        (
            {"location": "Brasserie Georges\n30 Cours de Verdun\r\n\n69002 Lyon"},
            "Brasserie Georges, 30 Cours de Verdun, 69002 Lyon",
        ),
    ],
)
def test_the_event_place_is_its_label_then_its_address(
    event: dict[str, object], place: str
) -> None:
    assert event_place(event) == place


@pytest.mark.parametrize(
    "event",
    [
        {"location": "https://meet.example.invalid/room"},
        {"location": "Room 2 - https://meet.example.invalid/room"},
        {"location": "Room\x002"},
        {"location": ""},
        {"location": " \n "},
        {"location": 7},
        {"location": None},
        {"location_address": "", "location": ""},
        {},
    ],
)
def test_a_link_or_an_empty_label_names_no_place(event: dict[str, object]) -> None:
    assert event_place(event) is None


def test_each_calendar_shape_names_its_place_in_the_same_way() -> None:
    """Graph separates name and address; Google and CalDAV give one label."""
    with_address = normalize_graph_event({"id": "m1", "location": _location()})
    label_only = normalize_graph_event(
        {"id": "m2", "location": {"displayName": "Brasserie Georges, Lyon"}}
    )
    assert event_place(with_address) == "Meeting room, 12 rue de Metz, 54000 Nancy, France"
    assert event_place(label_only) == "Brasserie Georges, Lyon"
    assert event_place({"location": "Brasserie Georges, Lyon"}) == "Brasserie Georges, Lyon"
