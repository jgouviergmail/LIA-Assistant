"""Every condition a weather card can carry owns its colour on the sheet, both ways.

The card's wash and its glyph's disc read ``--lia-weather-condition-color``
(ADR-332 amendment of 2026-12-12). A condition the renderer emits with no colour
on ``lia-components.css`` would fall back to the account's accent in silence; a
colour for a class nobody emits is a table that drifted from the renderer.
"""

from __future__ import annotations

import re

import pytest

from src.domains.agents.display.components.weather_card import (
    WEATHER_CONDITION_CLASSES,
    WeatherCard,
)
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

_CSS_PATH = repo_root_or_skip() / "apps" / "web" / "src" / "styles" / "lia-components.css"

#: A rule of the sheet: its selector list, then its declarations.
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_CONDITION = re.compile(r"^\.lia-weather--([a-z-]+)$")


def _coloured_conditions() -> set[str]:
    """The condition classes whose own rule declares the condition's colour."""
    css = re.sub(r"/\*[\s\S]*?\*/", "", _CSS_PATH.read_text(encoding="utf-8"))
    coloured: set[str] = set()
    for selectors, block in _RULE.findall(css):
        if "--lia-weather-condition-color:" not in block:
            continue
        for selector in selectors.split(","):
            match = _CONDITION.match(selector.strip())
            if match:
                coloured.add(match.group(1))
    return coloured


def test_the_sheet_colours_exactly_the_conditions_the_renderer_emits() -> None:
    assert _coloured_conditions() == set(WEATHER_CONDITION_CLASSES)


@pytest.mark.parametrize(
    ("reading", "expected"),
    [
        ({"weather_main": "Squall"}, "windy"),
        ({"weather_main": "Tornado"}, "tornado"),
        ({"icon": "01n"}, "clear-night"),
        ({"icon": "02n"}, "partly-cloudy-night"),
        ({"icon": "10d"}, "rainy"),
        ({"description": "thunder with rain"}, "stormy"),
        ({"description": "light snow showers"}, "snowy"),
        ({"description": "a sky nobody named"}, "default"),
        ({}, "default"),
    ],
)
def test_every_reading_lands_on_a_declared_condition(
    reading: dict[str, str], expected: str
) -> None:
    _icon, condition = WeatherCard()._visual_for_reading(reading)

    assert condition == expected
    assert condition in WEATHER_CONDITION_CLASSES


def test_every_table_entry_is_a_declared_condition() -> None:
    tables = (*WeatherCard.WEATHER_ICONS.values(), *WeatherCard.PROVIDER_ICONS.values())

    assert {condition for _icon, condition in tables} <= WEATHER_CONDITION_CLASSES
