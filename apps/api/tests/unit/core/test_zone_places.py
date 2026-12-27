"""Where a time zone lies, and the season a model is told of the person living there."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.core import zone_places
from src.core.zone_places import ZonePlace, place_of_zone
from src.domains.agents import prompts

pytestmark = pytest.mark.unit


@pytest.fixture
def _tables_read_again() -> Iterator[None]:
    zone_places._places.cache_clear()
    yield
    zone_places._places.cache_clear()


@pytest.mark.parametrize(
    ("zone", "country", "southern"),
    [
        ("Europe/Paris", "FR", False),
        ("Pacific/Auckland", "NZ", True),
        ("Africa/Asmara", "ER", False),  # its clock is written under Nairobi, in the south
        # The names browsers still report.
        ("America/Buenos_Aires", "AR", True),
        ("Asia/Calcutta", "IN", False),
        ("Europe/Kiev", "UA", False),
    ],
)
def test_a_zone_has_its_country_and_its_side(zone: str, country: str, southern: bool) -> None:
    assert place_of_zone(zone) == ZonePlace(country, southern)


@pytest.mark.parametrize("zone", ["UTC", "Etc/GMT-5", "Nowhere/Unknown", "", "Africa/Asmera"])
def test_what_the_tables_do_not_settle_has_no_place(zone: str) -> None:
    """The last one is Asmara's older name: the tables only say it follows Nairobi's clock."""
    assert place_of_zone(zone) is None


@pytest.mark.parametrize(
    ("month", "north", "south"),
    [
        (1, "Winter", "Summer"),
        (4, "Spring", "Autumn"),
        (7, "Summer", "Winter"),
        (11, "Autumn", "Spring"),
        (12, "Winter", "Summer"),
    ],
)
def test_the_seasons_are_the_other_way_round(month: int, north: str, south: str) -> None:
    assert prompts.get_season(month, "en") == north
    assert prompts.get_season(month, "en", southern=True) == south


def _season_told(zone: str) -> str:
    line = prompts.get_current_datetime_context(zone, "en")
    return line.split(" | ")[0].rsplit(" - ", 1)[1]


def test_the_line_a_prompt_reads_names_the_season_of_their_place() -> None:
    """One instant, two sides of the equator, whatever the day this runs."""
    month = int(prompts.get_current_datetime_context("Pacific/Auckland").split("ISO: ")[1][5:7])

    assert _season_told("Pacific/Auckland") == prompts.get_season(month, "en", southern=True)
    assert _season_told("Pacific/Auckland") != prompts.get_season(month, "en")
    assert _season_told("Etc/GMT-12") == prompts.get_season(month, "en")


@pytest.mark.usefixtures("_tables_read_again")
def test_an_unreadable_table_never_costs_the_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    def unreadable(_package: str) -> None:
        raise ModuleNotFoundError("tzdata")

    monkeypatch.setattr(zone_places.resources, "files", unreadable)

    assert place_of_zone("Pacific/Auckland") is None
    assert "Timezone: Pacific/Auckland" in prompts.get_current_datetime_context(
        "Pacific/Auckland", "en"
    )
