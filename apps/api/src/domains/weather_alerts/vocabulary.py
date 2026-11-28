"""What a weather alert rule watches, and within which bounds.

A rule names ONE measure, a comparison (at least / at most), a threshold within
the measure's bounds, a window (now, or the next 24 hours), the places it
watches (the person's last known position, their home, or both) and a severity.

The bounds are ONE table (:data:`METRIC_SPECS`): the API publishes it, the
request validator and the assistant's tools enforce it, the settings form reads
it (ADR-184: what a validator can reject, its producer can read). A registry
keyed by an enum is held complete at boot (:func:`assert_metric_specs_complete`).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from src.infrastructure.startup.errors import StartupCompletenessError


class AlertMetric(StrEnum):
    """A measure a rule can watch, in the unit the person reads it in."""

    TEMPERATURE = "temperature"
    PRECIPITATION_PROBABILITY = "precipitation_probability"
    WIND_SPEED = "wind_speed"
    WIND_GUST = "wind_gust"
    UV_INDEX = "uv_index"
    HUMIDITY = "humidity"
    THUNDERSTORM_PROBABILITY = "thunderstorm_probability"
    CLOUD_COVER = "cloud_cover"


class AlertOperator(StrEnum):
    """How the reading is compared to the threshold (both bounds included)."""

    AT_LEAST = "gte"
    AT_MOST = "lte"


#: How a comparison is written beside its threshold, in a notification and on a card alike.
COMPARISON_SYMBOLS: dict[AlertOperator, str] = {
    AlertOperator.AT_LEAST: "≥",
    AlertOperator.AT_MOST: "≤",
}


class AlertWindow(StrEnum):
    """When the reading is looked for: the current conditions, or any forecast hour ahead."""

    NOW = "now"
    NEXT_24H = "next_24h"


class AlertPlace(StrEnum):
    """Which of the person's places a rule watches."""

    EVERYWHERE = "all"
    POSITION = "position"
    HOME = "home"


class AlertSeverity(StrEnum):
    """How a rule's notification weighs; a CRITICAL one passes the quiet hours."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class OfficialLevel(StrEnum):
    """From which level the authorities' alerts are notified (``off``: never).

    The order is the authorities' (Google ``severity``): an EXTREME alert passes
    the quiet hours, as a red vigilance would wake anyone (owner decision 2026-11-20).
    """

    OFF = "off"
    MINOR = "minor"
    MODERATE = "moderate"
    SEVERE = "severe"
    EXTREME = "extreme"


#: The levels in rising order, ``off`` excluded: a level is notified when it is
#: at or above the person's threshold.
OFFICIAL_LEVEL_ORDER: tuple[OfficialLevel, ...] = (
    OfficialLevel.MINOR,
    OfficialLevel.MODERATE,
    OfficialLevel.SEVERE,
    OfficialLevel.EXTREME,
)


@dataclass(frozen=True, slots=True)
class MetricSpec:
    """A measure's unit and the bounds a threshold must sit within.

    Attributes:
        unit: The unit the person reads (``°C``, ``%``, ``km/h``; ``""`` for the UV index).
        minimum: The lowest threshold accepted.
        maximum: The highest threshold accepted.
        step: The settings form's step (the API accepts any value within the bounds).
    """

    unit: str
    minimum: float
    maximum: float
    step: float


METRIC_SPECS: dict[AlertMetric, MetricSpec] = {
    AlertMetric.TEMPERATURE: MetricSpec("°C", -40.0, 55.0, 1.0),
    AlertMetric.PRECIPITATION_PROBABILITY: MetricSpec("%", 5.0, 100.0, 5.0),
    AlertMetric.WIND_SPEED: MetricSpec("km/h", 5.0, 160.0, 5.0),
    AlertMetric.WIND_GUST: MetricSpec("km/h", 10.0, 200.0, 5.0),
    AlertMetric.UV_INDEX: MetricSpec("", 1.0, 12.0, 1.0),
    AlertMetric.HUMIDITY: MetricSpec("%", 10.0, 100.0, 5.0),
    AlertMetric.THUNDERSTORM_PROBABILITY: MetricSpec("%", 5.0, 100.0, 5.0),
    AlertMetric.CLOUD_COVER: MetricSpec("%", 0.0, 100.0, 5.0),
}


@dataclass(frozen=True, slots=True)
class AlertPreset:
    """A ready-made rule the settings offer (the weather POC's « presets »).

    Its NAME is the reader's: the form fills it from the preset's key in the
    person's language, and the person may change it.
    """

    key: str
    metric: AlertMetric
    operator: AlertOperator
    threshold: float
    window: AlertWindow
    severity: AlertSeverity


ALERT_PRESETS: tuple[AlertPreset, ...] = (
    AlertPreset(
        "frost",
        AlertMetric.TEMPERATURE,
        AlertOperator.AT_MOST,
        2.0,
        AlertWindow.NEXT_24H,
        AlertSeverity.CRITICAL,
    ),
    AlertPreset(
        "heat",
        AlertMetric.TEMPERATURE,
        AlertOperator.AT_LEAST,
        32.0,
        AlertWindow.NEXT_24H,
        AlertSeverity.CRITICAL,
    ),
    AlertPreset(
        "rain",
        AlertMetric.PRECIPITATION_PROBABILITY,
        AlertOperator.AT_LEAST,
        60.0,
        AlertWindow.NEXT_24H,
        AlertSeverity.WARNING,
    ),
    AlertPreset(
        "wind",
        AlertMetric.WIND_SPEED,
        AlertOperator.AT_LEAST,
        45.0,
        AlertWindow.NEXT_24H,
        AlertSeverity.WARNING,
    ),
    AlertPreset(
        "thunderstorm",
        AlertMetric.THUNDERSTORM_PROBABILITY,
        AlertOperator.AT_LEAST,
        35.0,
        AlertWindow.NEXT_24H,
        AlertSeverity.CRITICAL,
    ),
    AlertPreset(
        "clear_sky",
        AlertMetric.CLOUD_COVER,
        AlertOperator.AT_MOST,
        20.0,
        AlertWindow.NEXT_24H,
        AlertSeverity.INFO,
    ),
)


def threshold_within_bounds(metric: AlertMetric, threshold: float) -> bool:
    """Whether a threshold sits within its measure's published bounds."""
    spec = METRIC_SPECS[metric]
    return spec.minimum <= threshold <= spec.maximum


def official_level_reached(severity: str, threshold: OfficialLevel) -> bool:
    """Whether an authority's alert, by its Google severity, reaches the person's level.

    Args:
        severity: The provider's severity (``EXTREME``, ``SEVERE``, ``MODERATE``,
            ``MINOR``; anything else is unspecified and never reaches a level).
        threshold: The person's level; ``off`` is never reached.

    Returns:
        True when the alert is at or above the level.
    """
    if threshold is OfficialLevel.OFF:
        return False
    try:
        level = OfficialLevel(severity.lower())
    except ValueError:
        return False
    if level is OfficialLevel.OFF:
        return False
    return OFFICIAL_LEVEL_ORDER.index(level) >= OFFICIAL_LEVEL_ORDER.index(threshold)


def assert_metric_specs_complete() -> None:
    """Refuse to boot on a measure without bounds, or presets outside them.

    Raises:
        StartupCompletenessError: A measure has no spec, a spec's bounds are
            inverted, or a preset's threshold is outside its measure's bounds.
    """
    missing = set(AlertMetric) - set(METRIC_SPECS)
    if missing:
        raise StartupCompletenessError(
            f"weather alert metrics without bounds: {sorted(m.value for m in missing)}"
        )
    inverted = [m.value for m, spec in METRIC_SPECS.items() if spec.minimum >= spec.maximum]
    if inverted:
        raise StartupCompletenessError(f"weather alert metrics with inverted bounds: {inverted}")
    stray = [p.key for p in ALERT_PRESETS if not threshold_within_bounds(p.metric, p.threshold)]
    if stray:
        raise StartupCompletenessError(f"weather alert presets outside their bounds: {stray}")
