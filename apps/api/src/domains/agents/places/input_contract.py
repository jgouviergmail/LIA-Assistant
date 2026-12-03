"""Public routes into a Places lookup, in the wrapper's precedence order."""

from typing import TypedDict

from src.domains.agents.registry.input_contracts import InputAlternative

PLACES_INPUT_ALTERNATIVES = (
    InputAlternative(("place_ids",)),
    InputAlternative(("place_id",)),
    InputAlternative(("query",)),
    InputAlternative(("location",)),
    InputAlternative(("place_type",), context=("position",)),
)


def _normalized_criterion(value: str | None) -> str | None:
    """Normalize empty criteria before mode selection or any paid request."""
    return (value.strip() or None) if value is not None else None


class PlacesCriteria(TypedDict):
    """Meaningful public criteria, before deciding which Places mode to execute."""

    query: str | None
    location: str | None
    place_type: str | None
    place_id: str | None
    place_ids: list[str]


def normalized_criteria(
    query: str | None,
    location: str | None,
    place_type: str | None,
    place_id: str | None,
    place_ids: list[str] | None,
) -> PlacesCriteria:
    """Normalize only criteria, retaining ID precedence and meaningful list order."""
    return {
        "query": _normalized_criterion(query),
        "location": _normalized_criterion(location),
        "place_type": _normalized_criterion(place_type),
        "place_id": _normalized_criterion(place_id),
        "place_ids": [
            clean for value in (place_ids or []) if (clean := _normalized_criterion(value))
        ],
    }


def location_supplies_query(query: str, place_type: str | None, geocoded_viewport: bool) -> bool:
    """Keep a location as text when it is the only criterion, even with a viewport."""
    return not geocoded_viewport or (not query and not place_type)
