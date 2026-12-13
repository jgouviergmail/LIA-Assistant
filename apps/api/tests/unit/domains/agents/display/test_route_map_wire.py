"""A route card's map attribute is the model the page reads: built exactly, refused whole.

The page reads `data-route-map` through its door and the strict-objects guard holds its
schema to `RouteMapV1` (ADR-411): these tests pin the bytes the page parses and the cases
the model refuses, where the card keeps its plain hero.
"""

import html
import re

import pytest

from src.domains.agents.display.components.route_map import render_route_map

pytestmark = pytest.mark.unit

FALLBACK = '<img src="x" alt="">'


def _route(
    index: int = 0,
    polyline: object = "??__",
    distance: object = 10,
    duration: object = 20,
) -> dict[str, object]:
    return {
        "id": f"route-{index}",
        "polyline": polyline,
        "distance_meters": distance,
        "duration_seconds": duration,
    }


def _source(**overrides: object) -> dict[str, object]:
    return {
        "version": 1,
        "primary_id": "route-1",
        "routes": [_route(0), _route(1)],
        "omitted_count": 2,
        **overrides,
    }


def _wire(rendered: str) -> str:
    match = re.search(r'data-route-map="([^"]*)"', rendered)
    assert match is not None
    return html.unescape(match.group(1))


def test_the_attribute_is_the_contract_byte_for_byte() -> None:
    # A measure the provider gave unreadably is unknown, never coerced; a key the
    # provider added never reaches the page.
    source = _source(
        routes=[_route(0), _route(1, distance=True, duration=-1)],
        provider="never sent",
    )

    assert _wire(render_route_map(source, FALLBACK)) == (
        '{"version":1,"primary_id":"route-1","routes":['
        '{"id":"route-0","polyline":"??__","distance_meters":10,"duration_seconds":20},'
        '{"id":"route-1","polyline":"??__","distance_meters":null,"duration_seconds":null}'
        '],"omitted_count":2}'
    )
    assert render_route_map(source, FALLBACK).endswith(f"{FALLBACK}</div>")


@pytest.mark.parametrize(
    "source",
    [
        _source(version=2),
        _source(routes=[]),
        _source(routes=[_route(index % 8) for index in range(9)]),
        _source(routes=[_route(8)], primary_id="route-8"),
        _source(routes=[_route(1), _route(1)]),
        _source(primary_id="route-5"),
        _source(primary_id=1),
        _source(omitted_count=9),
        _source(omitted_count=True),
        _source(routes=[_route(0), _route(1, polyline="?")]),
        _source(routes=[_route(0), _route(1, polyline=7)]),
        _source(routes=[_route(0), "route-1"]),
        "not a mapping",
    ],
    ids=[
        "another-version",
        "no-route",
        "nine-routes",
        "route-id-out-of-range",
        "same-id-twice",
        "primary-not-drawn",
        "primary-not-a-string",
        "too-many-omitted",
        "omitted-a-boolean",
        "line-too-short",
        "line-not-a-string",
        "route-not-a-mapping",
        "no-mapping",
    ],
)
def test_what_the_contract_refuses_keeps_the_plain_hero(source: object) -> None:
    assert render_route_map(source, FALLBACK) == FALLBACK
