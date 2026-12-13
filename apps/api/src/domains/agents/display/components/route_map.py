"""Closed, bounded HTML presentation contract; never raw provider dictionaries.

The map's attribute is built from a model, the contract the page reads through its door
(`apps/web/src/lib/route-map-data.ts`, held to it by `test_web_strict_objects_guard.py`,
ADR-411): what the model refuses draws no map, and the card keeps its fallback.
"""

import json
from collections.abc import Mapping
from typing import Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)

from src.domains.agents.display.escaping import escape_html
from src.domains.agents.display.values import nonnegative_integer


class RouteMapRoute(BaseModel):
    """One route of a card's map: its line and, when the provider said them, its measures."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: StrictStr = Field(
        pattern=r"^route-[0-7]$", description="The route's place among the card's routes."
    )
    polyline: StrictStr = Field(
        min_length=2, max_length=100_000, description="Its line, in the encoded polyline format."
    )
    distance_meters: StrictInt | None = Field(ge=0, description="Its length, when known.")
    duration_seconds: StrictInt | None = Field(ge=0, description="Its time, when known.")


class RouteMapV1(BaseModel):
    """The `data-route-map` attribute a route card's map is drawn from."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1] = Field(default=1, description="The attribute's wire version.")
    primary_id: StrictStr = Field(description="The route drawn first: one of the routes.")
    routes: list[RouteMapRoute] = Field(
        min_length=1, max_length=8, description="The routes drawn, in the card's order."
    )
    omitted_count: StrictInt = Field(ge=0, le=8, description="Routes the map leaves out.")

    @model_validator(mode="after")
    def coherent(self) -> Self:
        """Each route is named once, and the first one drawn is among them."""
        ids = [route.id for route in self.routes]
        if len(set(ids)) != len(ids) or self.primary_id not in ids:
            raise ValueError("Route ids are unique and the primary route is one of them")
        return self


def _route(route: Mapping[str, object]) -> dict[str, object]:
    """A provider's route, its measures read without coercion (an unreadable one is unknown)."""
    return {
        "id": route.get("id"),
        "polyline": route.get("polyline"),
        "distance_meters": nonnegative_integer(route.get("distance_meters")),
        "duration_seconds": nonnegative_integer(route.get("duration_seconds")),
    }


def render_route_map(source: object, fallback: str) -> str:
    """Wrap a card's hero in the map its routes draw, or leave it as it is.

    Args:
        source: The card's `route_map` payload, untrusted.
        fallback: The hero drawn without a map.

    Returns:
        The hero inside a bounded map marker, or the fallback alone.
    """
    if not isinstance(source, Mapping) or source.get("version") != 1:
        return fallback
    routes = source.get("routes")
    if not isinstance(routes, list) or not all(isinstance(route, Mapping) for route in routes):
        return fallback
    try:
        route_map = RouteMapV1.model_validate(
            {
                "primary_id": source.get("primary_id"),
                "routes": [_route(route) for route in routes],
                "omitted_count": nonnegative_integer(source.get("omitted_count")),
            }
        )
    except ValidationError:
        return fallback
    wire = json.dumps(route_map.model_dump(mode="json"), separators=(",", ":"))
    return f'<div class="lia-route-map" data-route-map="{escape_html(wire)}">{fallback}</div>'
