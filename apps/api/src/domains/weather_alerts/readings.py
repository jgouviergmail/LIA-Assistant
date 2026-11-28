"""A weather reading as the rules compare it: one instant, the measures it supplied.

The client normalizes Google to the OWM ``metric`` shape (temperature in °C, wind
in m/s, chances as 0-1 fractions); a rule's threshold is in the unit the person
reads (km/h, %). This module is the ONE conversion between the two, so an
evaluation never compares a percentage to a fraction. A measure the provider did
not supply is absent from the reading, never a zero.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import isfinite

from src.domains.weather_alerts.vocabulary import AlertMetric

#: OWM ``metric`` wind is in metres per second; the person reads km/h.
_MS_TO_KMH = 3.6


@dataclass(frozen=True, slots=True)
class Reading:
    """The measures supplied for one instant.

    Attributes:
        at: The instant (aware, UTC): the observation, or the forecast hour's start.
        values: Each supplied measure, in the unit its rule compares.
    """

    at: datetime
    values: Mapping[AlertMetric, float] = field(default_factory=dict)


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if isfinite(number) else None


def _scaled(value: object, factor: float) -> float | None:
    number = _number(value)
    return None if number is None else round(number * factor, 1)


def reading_from_entry(entry: Mapping[str, object]) -> Reading | None:
    """Project one OWM-shaped entry (current conditions or a forecast hour).

    Args:
        entry: The client's entry (``dt`` epoch seconds, ``main``, ``wind``,
            ``uvi``, ``clouds``, ``pop``, ``thunder_pop``).

    Returns:
        The reading, or ``None`` when the entry carries no instant.
    """
    epoch = _number(entry.get("dt"))
    if epoch is None:
        return None
    main, wind = _mapping(entry.get("main")), _mapping(entry.get("wind"))
    candidates: dict[AlertMetric, float | None] = {
        AlertMetric.TEMPERATURE: _scaled(main.get("temp"), 1.0),
        AlertMetric.HUMIDITY: _scaled(main.get("humidity"), 1.0),
        AlertMetric.WIND_SPEED: _scaled(wind.get("speed"), _MS_TO_KMH),
        AlertMetric.WIND_GUST: _scaled(wind.get("gust"), _MS_TO_KMH),
        AlertMetric.UV_INDEX: _scaled(entry.get("uvi"), 1.0),
        AlertMetric.CLOUD_COVER: _scaled(_mapping(entry.get("clouds")).get("all"), 1.0),
        AlertMetric.PRECIPITATION_PROBABILITY: _scaled(entry.get("pop"), 100.0),
        AlertMetric.THUNDERSTORM_PROBABILITY: _scaled(entry.get("thunder_pop"), 100.0),
    }
    try:
        at = datetime.fromtimestamp(epoch, UTC)
    except OverflowError, OSError, ValueError:
        return None
    return Reading(at=at, values={metric: v for metric, v in candidates.items() if v is not None})


def readings_from_forecast(forecast: Mapping[str, object]) -> list[Reading]:
    """Every forecast hour of an OWM-shaped forecast (``{"list": [...]}``), in order."""
    entries = forecast.get("list")
    if not isinstance(entries, Sequence) or isinstance(entries, str | bytes):
        return []
    readings = [
        reading
        for entry in entries
        if isinstance(entry, Mapping) and (reading := reading_from_entry(entry)) is not None
    ]
    return sorted(readings, key=lambda reading: reading.at)
