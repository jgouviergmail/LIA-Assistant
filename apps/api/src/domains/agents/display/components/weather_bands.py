"""The bands a weather reading is read in: the UV index and the US EPA air quality index.

A band is a number's reading for a person (« Faible », « Modéré »), so it is a
card label (``core/i18n_cards``) in the six languages, never a table of words
held here. An unreadable or negative reading has no band: a card never claims a
health risk nobody measured.
"""

from __future__ import annotations

from src.core.i18n_cards import CardLabel, card_label
from src.domains.agents.display.values import nonnegative_number

#: Upper bound (inclusive) of each UV band, from the WHO scale; past the last, extreme.
_UV_BANDS: tuple[tuple[float, CardLabel], ...] = (
    (2, "weather_uv_low"),
    (5, "weather_uv_moderate"),
    (7, "weather_uv_high"),
    (10, "weather_uv_very_high"),
)

#: Upper bound (inclusive) of each US EPA AQI band; past the last, hazardous.
_AQI_BANDS: tuple[tuple[float, CardLabel], ...] = (
    (50, "air_quality_good"),
    (100, "air_quality_moderate"),
    (150, "air_quality_sensitive"),
    (200, "air_quality_unhealthy"),
    (300, "air_quality_very_unhealthy"),
)


def _band(
    value: object, bands: tuple[tuple[float, CardLabel], ...], last: CardLabel
) -> CardLabel | None:
    number = nonnegative_number(value)
    if number is None:
        return None
    return next((label for bound, label in bands if number <= bound), last)


def uv_band(value: object, language: str) -> str:
    """The UV index's band in the reader's language.

    Args:
        value: The provider's UV index (a number, or its text).
        language: The reader's language (resolved like every card label).

    Returns:
        The band's name, or ``""`` when the reading is not a non-negative number.
    """
    label = _band(value, _UV_BANDS, "weather_uv_extreme")
    return card_label(label, language) if label else ""


def aqi_band(value: object, language: str) -> str:
    """A legacy numeric US EPA air quality index's band in the reader's language.

    Args:
        value: The index (a number, or its text).
        language: The reader's language (resolved like every card label).

    Returns:
        The band's name, or ``""`` when the reading is not a non-negative number.
    """
    label = _band(value, _AQI_BANDS, "air_quality_hazardous")
    return card_label(label, language) if label else ""
