"""Every reading of a place, event, file or contact declares exactly what it fetched.

ADR-022 amendment 2026-12-04. The one merge door lets a card keep a richer
reading of its item when a narrower one follows in the same turn; that rests on
each producer declaring its ``coverage`` truthfully — the very projection its
request sent, plus any enrichment it attached. These tests record what each
client was ASKED for and compare it with what each item declares, so the two
cannot drift. A reading that cannot say what it carries declares nothing.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from src.core.constants import (
    GOOGLE_CALENDAR_DETAILS_FIELDS,
    GOOGLE_CALENDAR_LIST_FIELDS,
    GOOGLE_CALENDAR_SEARCH_FIELDS,
    GOOGLE_DRIVE_DETAILS_FIELDS,
    GOOGLE_DRIVE_LIST_FIELDS,
    GOOGLE_DRIVE_SEARCH_FIELDS,
)
from src.domains.agents.tools import (
    calendar_tools,
    drive_tools,
    google_contacts_tools,
    location_resolution,
    places_tools,
    runtime_helpers,
)
from src.domains.agents.tools.calendar_tools import GetEventDetailsTool, SearchEventsTool
from src.domains.agents.tools.drive_tools import GetFileDetailsTool, ListFilesTool, SearchFilesTool
from src.domains.agents.tools.google_contacts_tools import (
    GetContactDetailsTool,
    ListContactsTool,
    SearchContactsTool,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.places_tools import GetPlaceDetailsTool, SearchPlacesTool
from src.domains.connectors.clients.google_places_client import (
    PLACE_DETAILS_FIELDS,
    place_search_fields,
)

pytestmark = pytest.mark.unit

USER = UUID("00000000-0000-4000-8000-000000000001")
CUSTOM_EVENT_FIELDS = ["summary", "attendees"]


def _declared(output: UnifiedToolOutput) -> list[list[str] | None]:
    return [item.meta.coverage for item in output.registry_updates.values()]


def _sent(call: Any) -> list[str]:
    return sorted(set(call.kwargs["fields"]))


# --------------------------------------------------------------------- places


def test_the_place_masks_nest_so_a_narrower_reading_is_known() -> None:
    lite, full = set(place_search_fields("lite")), set(place_search_fields("full"))
    assert lite < full < set(PLACE_DETAILS_FIELDS)


@pytest.fixture
def offline_places(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime_helpers, "get_user_language_safe", AsyncMock(return_value="en"))
    monkeypatch.setattr(runtime_helpers, "get_original_user_message", lambda runtime: "")
    position = location_resolution.ResolvedLocation(lat=47.5, lon=6.79, source="browser")
    monkeypatch.setattr(
        location_resolution, "resolve_implicit_location", AsyncMock(return_value=position)
    )
    monkeypatch.setattr(
        location_resolution, "resolve_location", AsyncMock(return_value=(position, None))
    )
    monkeypatch.setattr(places_tools, "apply_street_view_fallback", AsyncMock())


def _place(place_id: str = "place-1") -> dict[str, object]:
    return {
        "id": place_id,
        "displayName": {"text": "Riverside"},
        "location": {"latitude": 47.51, "longitude": 6.8},
    }


@pytest.mark.usefixtures("offline_places")
@pytest.mark.parametrize("detail_level", ["lite", "full"])
@pytest.mark.parametrize("mode", ["text", "nearby"])
async def test_a_place_search_declares_the_tier_it_paid_for(detail_level: str, mode: str) -> None:
    client = MagicMock()
    client.search_text = AsyncMock(return_value={"places": [_place()], "from_cache": False})
    client.search_nearby = AsyncMock(return_value={"places": [_place()], "from_cache": False})
    tool = SearchPlacesTool()
    arguments = {"query": "park"} if mode == "text" else {"place_type": "park"}

    output = tool.format_registry_response(
        await tool.execute_api_call(client, USER, detail_level=detail_level, **arguments)
    )

    called = client.search_text if mode == "text" else client.search_nearby
    assert called.await_args.kwargs["detail_level"] == detail_level
    assert _declared(output) == [sorted(place_search_fields(detail_level))]


@pytest.mark.usefixtures("offline_places")
@pytest.mark.parametrize("air_quality", [False, True])
async def test_place_details_declare_the_details_mask_and_what_they_attached(
    air_quality: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def attach(details: dict[str, Any], *_: object) -> None:
        if air_quality:
            details["has_air_quality"] = True

    deps = MagicMock()
    deps.get_connector_service = AsyncMock()
    monkeypatch.setattr(GetPlaceDetailsTool, "_get_deps_or_fallback", lambda self, r: (False, deps))
    monkeypatch.setattr(places_tools, "attach_place_air_quality", attach)
    client = MagicMock()
    client.get_place_details = AsyncMock(side_effect=lambda place_id, use_cache: _place(place_id))
    tool = GetPlaceDetailsTool()

    single = tool.format_registry_response(await tool.execute_api_call(client, USER, place_id="a"))
    batch = tool.format_registry_response(
        await tool.execute_api_call(client, USER, place_ids=["a", "b"])
    )

    expected_single = sorted([*PLACE_DETAILS_FIELDS, *(["airQuality"] if air_quality else [])])
    assert _declared(single) == [expected_single]
    # A batch never measures the air: it declares the details mask alone.
    assert _declared(batch) == [sorted(PLACE_DETAILS_FIELDS)] * 2


# ------------------------------------------------------------------- calendar


def test_the_calendar_projections_nest() -> None:
    assert (
        set(GOOGLE_CALENDAR_LIST_FIELDS)
        < set(GOOGLE_CALENDAR_SEARCH_FIELDS)
        < set(GOOGLE_CALENDAR_DETAILS_FIELDS)
    )


def _event(event_id: str = "evt-1") -> dict[str, object]:
    return {
        "id": event_id,
        "summary": "Review",
        "start": {"dateTime": "2026-12-05T10:00:00+01:00"},
        "end": {"dateTime": "2026-12-05T11:00:00+01:00"},
    }


@pytest.fixture
def offline_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(calendar_tools, "resolve_event_calendar", AsyncMock(return_value="primary"))
    monkeypatch.setattr(
        calendar_tools.ConnectorTool,
        "get_user_preferences_safe",
        AsyncMock(return_value=("Europe/Paris", "fr")),
    )


@pytest.mark.usefixtures("offline_calendar")
@pytest.mark.parametrize("fields", [None, CUSTOM_EVENT_FIELDS], ids=["default", "custom"])
async def test_event_details_declare_the_fields_they_asked_for(fields: list[str] | None) -> None:
    client = MagicMock()
    client.connector_type = "google_calendar"
    client.get_event = AsyncMock(side_effect=lambda event_id, **_: _event(event_id))
    tool = GetEventDetailsTool()

    single = tool.format_registry_response(
        await tool.execute_api_call(client, USER, event_id="evt-1", fields=fields)
    )
    sent = _sent(client.get_event.await_args)
    batch = tool.format_registry_response(
        await tool.execute_api_call(client, USER, event_ids=["evt-1", "evt-2"], fields=fields)
    )

    assert _declared(single) == [sent]
    assert _declared(batch) == [_sent(client.get_event.await_args)] * 2


@pytest.mark.parametrize("fields", [None, CUSTOM_EVENT_FIELDS], ids=["default", "custom"])
async def test_an_event_search_declares_the_fields_it_asked_for(
    fields: list[str] | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        calendar_tools, "get_user_preferences", AsyncMock(return_value=("UTC", "en", None))
    )
    monkeypatch.setattr(calendar_tools, "resolve_calendar_name", AsyncMock(return_value="primary"))
    monkeypatch.setattr(
        calendar_tools.ConnectorTool,
        "get_user_preferences_safe",
        AsyncMock(return_value=("Europe/Paris", "fr")),
    )
    from src.domains.connectors.preferences import owner_defaults

    monkeypatch.setattr(owner_defaults, "read_owner_preference_name", AsyncMock(return_value=None))
    client = MagicMock()
    client.connector_type = "google_calendar"
    client.list_events = AsyncMock(return_value={"items": [_event()], "truncated": False})
    tool = SearchEventsTool()

    output = tool.format_registry_response(await tool.execute_api_call(client, USER, fields=fields))

    assert _declared(output) == [_sent(client.list_events.await_args)]


# ---------------------------------------------------------------------- drive


def test_the_drive_projections_nest() -> None:
    assert (
        set(GOOGLE_DRIVE_LIST_FIELDS)
        < set(GOOGLE_DRIVE_SEARCH_FIELDS)
        < set(GOOGLE_DRIVE_DETAILS_FIELDS)
    )


def _file(file_id: str = "file-1", mime: str = "text/plain") -> dict[str, object]:
    return {"id": file_id, "name": f"{file_id}.txt", "mimeType": mime}


@pytest.fixture
def offline_drive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        drive_tools.ConnectorTool,
        "get_user_preferences_safe",
        AsyncMock(return_value=("Europe/Paris", "fr")),
    )
    monkeypatch.setattr(drive_tools, "_resolve_parent_paths", AsyncMock())


@pytest.mark.usefixtures("offline_drive")
@pytest.mark.parametrize("fields", [None, ["name", "size"]], ids=["default", "custom"])
async def test_a_drive_search_and_listing_declare_the_fields_they_asked_for(
    fields: list[str] | None,
) -> None:
    client = MagicMock()
    client.search_files = AsyncMock(return_value={"files": [_file()]})
    client.list_files = AsyncMock(return_value={"files": [_file()]})

    search = SearchFilesTool()
    found = search.format_registry_response(
        await search.execute_api_call(client, USER, query="report", fields=fields)
    )
    listing = ListFilesTool()
    listed = listing.format_registry_response(
        await listing.execute_api_call(client, USER, fields=fields)
    )

    assert _declared(found) == [_sent(client.search_files.await_args)]
    assert _declared(listed) == [_sent(client.list_files.await_args)]


@pytest.mark.usefixtures("offline_drive")
async def test_file_details_declare_their_words_only_when_they_read_them() -> None:
    client = MagicMock()
    client.get_file_metadata = AsyncMock(side_effect=lambda file_id: _file(file_id))
    client.get_file_content = AsyncMock(return_value=b"The words of the file.")
    tool = GetFileDetailsTool()
    with_words = sorted([*GOOGLE_DRIVE_DETAILS_FIELDS, "content"])

    read = tool.format_registry_response(
        await tool.execute_api_call(client, USER, file_id="a", include_content=True)
    )
    unread = tool.format_registry_response(
        await tool.execute_api_call(client, USER, file_id="a", include_content=False)
    )
    batch = tool.format_registry_response(
        await tool.execute_api_call(client, USER, file_ids=["a", "b"], include_content=True)
    )
    client.get_file_content = AsyncMock(side_effect=[b"words", b""])
    partly = tool.format_registry_response(
        await tool.execute_api_call(client, USER, file_ids=["a", "b"], include_content=True)
    )

    assert _declared(read) == [with_words]
    assert _declared(unread) == [sorted(GOOGLE_DRIVE_DETAILS_FIELDS)]
    assert _declared(batch) == [with_words] * 2
    # One file of the batch had no words read: the batch declares none.
    assert _declared(partly) == [sorted(GOOGLE_DRIVE_DETAILS_FIELDS)] * 2


@pytest.mark.usefixtures("offline_drive")
async def test_a_folders_children_declare_the_listing_fields() -> None:
    client = MagicMock()
    client.get_file_metadata = AsyncMock(
        return_value=_file("folder", "application/vnd.google-apps.folder")
    )
    client.list_files = AsyncMock(return_value={"files": [_file("child")]})
    tool = GetFileDetailsTool()

    output = tool.format_registry_response(
        await tool.execute_api_call(client, USER, file_id="folder")
    )

    assert client.list_files.await_args.kwargs.get("fields") is None
    assert _declared(output) == [sorted(GOOGLE_DRIVE_LIST_FIELDS)]


# ------------------------------------------------------------------- contacts


def _person(name: str = "people/c1") -> dict[str, object]:
    return {"resourceName": name, "names": [{"displayName": "Ada"}]}


@pytest.fixture
def offline_contacts(monkeypatch: pytest.MonkeyPatch) -> None:
    # The registry's field mappings are not what these tests read.
    monkeypatch.setattr(
        google_contacts_tools,
        "normalize_field_names",
        lambda tool_name, fields: list(fields) if fields is not None else None,
    )


@pytest.mark.usefixtures("offline_contacts")
async def test_a_contact_search_declares_its_read_mask() -> None:
    client = MagicMock()
    client.search_contacts = AsyncMock(
        return_value={"results": [{"person": _person()}], "from_cache": True}
    )
    tool = SearchContactsTool()

    output = tool.format_registry_response(
        await tool.execute_api_call(client, USER, query="Ada", fields=["emails"])
    )

    # Its cache is keyed by the mask: even a cached answer carries it.
    assert _declared(output) == [_sent(client.search_contacts.await_args)]


@pytest.mark.usefixtures("offline_contacts")
@pytest.mark.parametrize("from_cache", [False, True])
async def test_a_contact_listing_declares_its_fields_fresh_or_cached(
    from_cache: bool,
) -> None:
    client = MagicMock()
    client.list_connections = AsyncMock(
        return_value={"connections": [_person()], "from_cache": from_cache}
    )
    tool = ListContactsTool()

    output = tool.format_registry_response(await tool.execute_api_call(client, USER))

    # Its cache is keyed by the fields read (``test_contacts_list_cache_identity``):
    # a cached page carries the fields asked for, like a fresh one.
    assert _declared(output) == [_sent(client.list_connections.await_args)]


@pytest.mark.usefixtures("offline_contacts")
async def test_contact_details_declare_their_mask_unless_a_fallback_mixed_the_batch() -> None:
    client = MagicMock()
    client.get_person = AsyncMock(side_effect=lambda resource_name, **_: _person(resource_name))
    tool = GetContactDetailsTool()

    single = tool.format_registry_response(
        await tool.execute_api_call(client, USER, resource_name="people/c1")
    )
    sent = _sent(client.get_person.await_args)
    client.get_person = AsyncMock(side_effect=[_person("people/c1"), ValueError("missing")])
    client.search_contacts = AsyncMock(return_value={"results": [{"person": _person("people/c2")}]})
    fell_back = tool.format_registry_response(
        await tool.execute_api_call(client, USER, resource_names=["people/c1", "people/c2"])
    )

    assert _declared(single) == [sent]
    # One contact came from the name fallback, read with the search defaults:
    # a batch that mixed two projections declares none.
    assert _declared(fell_back) == [None, None]
