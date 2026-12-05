"""A place fetched with others reads exactly as a place fetched alone.

``get_places_tool(place_ids=[...])`` used to build a "simplified" dict of its own
while ``get_places_tool(place_id=...)`` went through ``format_place_details``: the
batch paid the full details field mask, kept neither the photos, the hours, the
summary, the reviews nor the paid attributes, and skipped the Street View hero.
The registry merges last-write-wins per place id, so a batch fetched AFTER a
search replaced the search's photo-bearing item and the card lost its image
(production turn of 2026-12-04, two cards out of six).

The optional air quality stays a single-detail enrichment: a batch is a list,
and a list never fires one billed call pair per place (``places_environment``).
"""

import json
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.tool import ToolCall

from src.domains.agents.constants import STATE_KEY_CURRENT_TURN_ID
from src.domains.agents.data_registry.card_payload import card_payload
from src.domains.agents.data_registry.merge import with_read_epochs
from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.data_registry.state import merge_registry
from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.place_card import PlaceCard
from src.domains.agents.nodes import react_execution
from src.domains.agents.semantic.plan_proof_scope import READ_EPOCH_ORIGIN
from src.domains.agents.tools import location_resolution, places_tools, runtime_helpers
from src.domains.agents.tools.places_tools import GetPlaceDetailsTool, SearchPlacesTool
from src.domains.connectors import street_view
from src.domains.connectors.clients.google_places_client import place_search_fields

pytestmark = pytest.mark.unit

USER = UUID("00000000-0000-4000-8000-000000000001")
STREET_VIEW_URL = "/api/v1/connectors/street-view?location=47.51,6.8"


def _raw_place(place_id: str, *, photos: bool) -> dict[str, object]:
    """A details answer as Places API (New) returns it for the full field mask."""
    raw: dict[str, object] = {
        "id": place_id,
        "displayName": {"text": f"Riverside {place_id}"},
        "formattedAddress": "1 Test Quay, 25200 Montbéliard, France",
        "shortFormattedAddress": "1 Test Quay, Montbéliard",
        "location": {"latitude": 47.51, "longitude": 6.8},
        "types": ["park", "point_of_interest", "establishment"],
        "primaryTypeDisplayName": {"text": "Park"},
        "googleMapsUri": f"https://maps.google.com/?cid={len(place_id)}",
        "rating": 4.5,
        "userRatingCount": 320,
        "websiteUri": "https://example.test/park",
        "nationalPhoneNumber": "03 00 00 00 00",
        "internationalPhoneNumber": "+33 3 00 00 00 00",
        "editorialSummary": {"text": "A quiet riverside walk."},
        "currentOpeningHours": {
            "openNow": True,
            "weekdayDescriptions": ["Monday: 8:00 AM – 8:00 PM"],
        },
        "regularOpeningHours": {"weekdayDescriptions": ["Monday: 8:00 AM – 8:00 PM"]},
        "timeZone": {"id": "Europe/Paris"},
        "utcOffsetMinutes": 60,
        "allowsDogs": True,
        "goodForChildren": True,
        "accessibilityOptions": {"wheelchairAccessibleEntrance": True},
        "reviews": [
            {
                "rating": 5,
                "text": {"text": "Lovely walk."},
                "relativePublishTimeDescription": "a week ago",
                "publishTime": "2026-11-27T10:00:00Z",
                "authorAttribution": {"displayName": "REVIEWER"},
            }
        ],
    }
    if photos:
        raw["photos"] = [
            {
                "name": f"places/{place_id}/photos/one",
                "googleMapsUri": "https://maps.google.com/photo-one",
                "authorAttributions": [
                    {"displayName": "AUTHOR", "uri": "https://maps.google.com/contrib/1"}
                ],
            }
        ]
    return raw


@pytest.fixture(autouse=True)
def street_view_thumbnail(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Offline seams only; the producers, the formatter and the fallback stay real."""
    monkeypatch.setattr(runtime_helpers, "get_user_language_safe", AsyncMock(return_value="en"))
    monkeypatch.setattr(runtime_helpers, "get_original_user_message", lambda runtime: "")
    position = location_resolution.ResolvedLocation(lat=47.5, lon=6.79, source="browser")
    monkeypatch.setattr(
        location_resolution, "resolve_implicit_location", AsyncMock(return_value=position)
    )
    monkeypatch.setattr(
        location_resolution, "resolve_location", AsyncMock(return_value=(position, None))
    )
    monkeypatch.setattr(
        GetPlaceDetailsTool, "_get_deps_or_fallback", lambda self, runtime: (False, None)
    )
    thumbnail = AsyncMock(return_value=STREET_VIEW_URL)
    monkeypatch.setattr(street_view, "street_view_thumbnail_url", thumbnail)
    return thumbnail


def _client(*places: dict[str, object]) -> MagicMock:
    by_id = {str(place["id"]): place for place in places}
    client = MagicMock()
    client.get_place_details = AsyncMock(side_effect=lambda place_id, use_cache: by_id[place_id])
    client.search_text = AsyncMock(return_value={"places": list(places), "from_cache": False})
    return client


@pytest.mark.parametrize("photos", [True, False])
async def test_a_place_fetched_with_others_reads_as_a_place_fetched_alone(photos: bool) -> None:
    client = _client(_raw_place("riverside", photos=photos))
    tool = GetPlaceDetailsTool()

    single = await tool._execute_single(client, USER, "riverside", False)
    batch = await tool._execute_batch(client, USER, ["riverside"], False)

    assert batch["data"] == [single["data"]]
    # The image the card draws: the Places photo, else the Street View hero.
    expected = "/places/riverside/photos/one" if photos else STREET_VIEW_URL
    assert expected in str(batch["data"][0]["photo_url"])


async def test_a_batch_asks_street_view_only_for_its_places_without_a_photo(
    street_view_thumbnail: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    air_quality = AsyncMock()
    monkeypatch.setattr(places_tools, "attach_place_air_quality", air_quality)
    client = _client(_raw_place("pictured", photos=True), _raw_place("bare", photos=False))

    result = await GetPlaceDetailsTool()._execute_batch(client, USER, ["pictured", "bare"], False)

    by_id = {details["id"]: details for details in result["data"]}
    assert "/places/pictured/photos/one" in str(by_id["pictured"]["photo_url"])
    assert by_id["bare"]["photo_url"] == STREET_VIEW_URL
    street_view_thumbnail.assert_awaited_once_with(47.51, 6.8)
    # A batch is a list: no per-place billed air quality.
    air_quality.assert_not_awaited()


async def test_details_fetched_after_a_search_keep_the_card_image() -> None:
    """The production sequence: a search shows the place, a batch then details it."""
    client = _client(_raw_place("riverside", photos=True), _raw_place("harbour", photos=True))
    search = SearchPlacesTool()
    found = search.format_registry_response(
        await search.execute_api_call(client, USER, query="riverside walk")
    )
    details_tool = GetPlaceDetailsTool()
    detailed = details_tool.format_registry_response(
        await details_tool.execute_api_call(client, USER, place_ids=["riverside", "harbour"])
    )

    registry = merge_registry(
        merge_registry(None, found.registry_updates), detailed.registry_updates
    )

    for place_id in ("riverside", "harbour"):
        items = [item for item in registry.values() if item.payload.get("place_id") == place_id]
        assert len(items) == 1
        restored = RegistryItem.model_validate(json.loads(items[0].model_dump_json()))
        projected = card_payload(restored)
        assert projected is not None
        markup = PlaceCard().render(projected, RenderContext(language="en"))
        assert "lia-place__photo" in markup
        assert f"places/{place_id}/photos/one" in markup
        assert "AUTHOR" in markup


def _lite(raw: dict[str, object]) -> dict[str, object]:
    """What the lite search mask returns of the same place."""
    return {key: value for key, value in raw.items() if key in place_search_fields("lite")}


@pytest.mark.parametrize("order", ["details-first", "lite-first"])
async def test_a_lite_search_listed_beside_the_details_never_strips_the_card(order: str) -> None:
    """The residual of the production turn: two calls of one batch, in either order.

    Each reading is stamped as the ReAct funnel stamps it (a clean reading of the
    turn's first epoch); the batch settles through the one merge door; the card
    is rendered as the answer renders it.
    """
    raw = _raw_place("riverside", photos=True)
    client = _client(raw)
    client.search_nearby = AsyncMock(return_value={"places": [_lite(raw)], "from_cache": False})
    details_tool, search = GetPlaceDetailsTool(), SearchPlacesTool()
    detailed = details_tool.format_registry_response(
        await details_tool.execute_api_call(client, USER, place_ids=["riverside"])
    )
    lite = search.format_registry_response(
        await search.execute_api_call(client, USER, place_type="park", detail_level="lite")
    )
    readings = [detailed, lite] if order == "details-first" else [lite, detailed]
    calls = [ToolCall(name="get_places_tool", args={}, id=f"c{i}") for i in range(2)]
    updates = [
        {
            "messages": [ToolMessage(content="ok", tool_call_id=call["id"], name="x")],
            "registry": with_read_epochs(
                output.registry_updates,
                dict.fromkeys(output.registry_updates, READ_EPOCH_ORIGIN),
            ),
        }
        for call, output in zip(calls, readings, strict=True)
    ]
    state = {"messages": [], STATE_KEY_CURRENT_TURN_ID: 3, "current_turn_registry": {}}

    result = react_execution._merge(calls, updates, AIMessage(content="", tool_calls=calls), state)  # type: ignore[arg-type]

    held = result["current_turn_registry"]
    assert isinstance(held, dict)
    (item,) = held.values()
    projected = card_payload(item)
    assert projected is not None
    markup = PlaceCard().render(projected, RenderContext(language="en"))
    assert "lia-place__photo" in markup
    assert "lia-chip--stars" in markup
    assert "lia-place__summary" in markup
    assert "lia-place--open" in markup
