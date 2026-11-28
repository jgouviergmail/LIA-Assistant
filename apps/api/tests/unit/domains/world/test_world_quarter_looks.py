"""The World's storefronts wear the culture the catalogue states for their venue (ADR-396).

The look of a storefront is authored with the World (`language-quarter.ts`, compiled into the
scene catalogue) and the culture of a venue with the language catalogue (`catalog.VENUES`): one
fact declared twice, held equal here, so that neither can drift from the other.
"""

import json
from pathlib import Path

import pytest

from src.domains.language_learning.catalog import VENUES
from src.domains.world import collision

pytestmark = pytest.mark.unit

CAMPUS = Path(collision.__file__).parent / "assets" / "campus-v1.json"


def test_every_venue_keeps_one_storefront_in_the_culture_the_catalogue_states() -> None:
    world = json.loads(CAMPUS.read_text(encoding="utf-8"))["world"]
    looks = [
        (prop["key"].removeprefix("language-"), prop["look"])
        for prop in world["props"]
        if prop.get("look") is not None
    ]

    assert len(looks) == len({venue for venue, _ in looks}), "a venue with two storefronts"
    assert dict(looks) == {venue.id: venue.culture for venue in VENUES}


def test_the_server_walks_the_quarter_and_stops_at_its_counters() -> None:
    world = json.loads(CAMPUS.read_text(encoding="utf-8"))["world"]
    quarter = next(zone for zone in world["zones"] if zone["id"] == "language-quarter")
    station = next(prop for prop in world["props"] if prop.get("key") == "language-station")

    # The server's own collision map: the quarter's arrival is walkable, a counter is not.
    assert collision.fits(quarter["arrival"]["x"], quarter["arrival"]["y"])
    assert not collision.fits(
        station["x"] + station["width"] / 2, station["y"] + station["depth"] / 2
    )
