"""A card names its place once, the same for every entity that has one (ADR-335 amendment).

Owner directive (2026-12-06): a free location entry naming a correct city must resolve,
and a place written into the person's data keeps the words that name it. Measured on the
real replay: three meetings of one calendar — two with a structured address and a room for
label, one with only « Brasserie Georges, Lyon » — had no single field naming every place;
a plan cannot know at writing time which calendar answers. ``where`` is that field, on an
event and on a place alike, set where the date alias is set.
"""

from typing import Any

import pytest

from src.core.field_names import FIELD_EVENT_LOCATION_ADDRESS, FIELD_WHERE
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.places_formatting import format_place_details

pytestmark = pytest.mark.unit


class _Producer(ToolOutputMixin):
    tool_name = "get_events_tool"
    operation = "search"


def _event(**fields: Any) -> dict[str, Any]:
    event = {
        "id": "event-1",
        "summary": "Lunch",
        "start": {"dateTime": "2026-12-11T12:30:00+01:00"},
        "end": {"dateTime": "2026-12-11T14:00:00+01:00"},
        **fields,
    }
    output = _Producer().build_events_output([event], user_timezone="Europe/Paris", locale="fr")
    (item,) = output.registry_updates.values()
    payload: dict[str, Any] = item.payload
    return payload


def _place(raw: dict[str, Any]) -> dict[str, Any]:
    output = _Producer().build_places_output([format_place_details(raw, language="fr")])
    (item,) = output.registry_updates.values()
    payload: dict[str, Any] = item.payload
    return payload


def test_a_label_only_event_is_placed_by_its_label() -> None:
    card = _event(location="Brasserie Georges, Lyon")
    assert card[FIELD_WHERE] == "Brasserie Georges, Lyon"
    assert card["location"] == "Brasserie Georges, Lyon"


def test_an_event_with_an_address_keeps_its_room_name_before_it() -> None:
    """The structured address joins the label: the card says the place once."""
    card = _event(location="Salle Horizon", **{FIELD_EVENT_LOCATION_ADDRESS: "3 Place Bellecour"})
    assert card[FIELD_WHERE] == "Salle Horizon, 3 Place Bellecour"
    assert card["location"] == "Salle Horizon"
    assert FIELD_EVENT_LOCATION_ADDRESS not in card


@pytest.mark.parametrize("label", ["https://meet.example.invalid/abc", "", None])
def test_a_link_or_no_label_leaves_the_event_place_unset(label: str | None) -> None:
    """Unset, a chain to it is refused as empty: never a guessed place."""
    assert FIELD_WHERE not in _event(location=label)


def test_the_date_alias_is_still_set_from_a_known_clock_only() -> None:
    assert _event()["date"].startswith("2026-12-11T12:30:00")
    unknown_zone = {"dateTime": "2026-12-11T12:30:00", "timeZone": "Mars/Olympus_Mons"}
    assert "date" not in _event(start=unknown_zone)


def test_a_place_is_named_then_addressed() -> None:
    card = _place(
        {
            "id": "place-1",
            "displayName": {"text": "Musée des Confluences"},
            "formattedAddress": "86 Quai Perrache, 69002 Lyon, France",
        }
    )
    assert card[FIELD_WHERE] == "Musée des Confluences, 86 Quai Perrache, 69002 Lyon, France"
    assert card["address"] == "86 Quai Perrache, 69002 Lyon, France"


def test_a_place_without_a_name_is_never_given_one() -> None:
    """« Unknown » was written where Google gave no name: an invented fact (ADR-332)."""
    card = _place({"id": "place-2", "formattedAddress": "86 Quai Perrache, 69002 Lyon"})
    assert card["name"] == ""
    assert card[FIELD_WHERE] == "86 Quai Perrache, 69002 Lyon"
