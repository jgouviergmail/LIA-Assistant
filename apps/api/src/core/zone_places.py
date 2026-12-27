"""Where a time zone lies: its country, and its side of the equator.

The one reader of the IANA place table. Two answers hang on it: the region whose phone
numbers a person writes (``infrastructure/browser/stakes.py``) and the season they live in,
in the line telling a model the present (``domains/agents/prompts``).
"""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from typing import NamedTuple

import structlog

logger = structlog.get_logger(__name__)


class ZonePlace(NamedTuple):
    """The place whose clock a time zone keeps."""

    country: str
    southern: bool


@lru_cache(maxsize=1)
def _places() -> dict[str, ZonePlace]:
    """Every zone that belongs to a place, by its current and its older names (read once)."""
    try:
        tables = resources.files("tzdata.zoneinfo")
        table = tables.joinpath("zone.tab").read_text("utf-8")
        rules = tables.joinpath("tzdata.zi").read_text("utf-8")
    except (ModuleNotFoundError, OSError) as exc:
        logger.warning("zone_tables_unreadable", error_type=type(exc).__name__)
        return {}
    # « NZ  -3652+17446  Pacific/Auckland »: the latitude comes first, its sign with it.
    rows = (line.split("\t") for line in table.splitlines() if not line.startswith("#"))
    places = {row[2]: ZonePlace(row[0], row[1].startswith("-")) for row in rows if len(row) >= 3}
    # « L America/Argentina/Buenos_Aires America/Buenos_Aires »: the current name, then the
    # older one, which browsers still report. Where several places share the current name
    # (Asmara keeps its clock under Nairobi), an older name could be any of theirs.
    links = [line.split()[1:3] for line in rules.splitlines() if line.startswith("L ")]
    shared = {zone for zone, alias in links if alias in places}
    older = {
        alias: places[zone]
        for zone, alias in links
        if zone in places and zone not in shared and alias not in places
    }
    return places | older


def place_of_zone(name: str) -> ZonePlace | None:
    """The place whose clock a time zone keeps: where its person most likely lives.

    Args:
        name: An IANA zone, by its current name or an older one.

    Returns:
        Its place; None for a zone that belongs to none (``UTC``) or that the tables do
        not settle.
    """
    return _places().get(name)
