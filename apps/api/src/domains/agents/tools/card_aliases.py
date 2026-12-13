"""The fields a card adds so a plan can chain it by name (ADR-335 amendment).

A weather or route call chained to an event reads ``date`` and ``where`` the same on
every calendar, where ``start.dateTime`` and each provider's location shape differ: a
plan is written before it knows which calendar answers. A place card names its place the
same way, so an event created there keeps the venue's name beside its address. An alias
whose source is unknown stays unset: a chain to it is refused as empty, never fed a guess.
"""

from collections.abc import Mapping
from typing import Any

from src.core.field_names import FIELD_EVENT_LOCATION_ADDRESS, FIELD_WHERE
from src.core.place_text import place_text
from src.core.time_utils import parse_provider_datetime
from src.domains.connectors.clients.normalizers.event_location import event_place


def bind_event_aliases(event: dict[str, Any], start: Mapping[str, Any]) -> None:
    """Set an event card's date and place aliases from its own normalized fields.

    The date is an instant only when its source clock is known; the place is the one
    text naming it (``event_place``). A calendar's structured address is then part of
    the place, so the card says it once: as its place.

    Args:
        event: The event payload, its dates already in the person's zone.
        start: The event's start object.
    """
    if start.get("dateTime") and parse_provider_datetime(start) is not None:
        event["date"] = start["dateTime"]
    place = event_place(event)
    event.pop(FIELD_EVENT_LOCATION_ADDRESS, None)
    if place is not None:
        event[FIELD_WHERE] = place


def bind_place_aliases(place: dict[str, Any]) -> None:
    """Set a place card's ``where``: its name, then its address (``core.place_text``).

    Args:
        place: The place payload, as the Places formatter built it.
    """
    text = place_text(place.get("name"), place.get("address"))
    if text is not None:
        place[FIELD_WHERE] = text
