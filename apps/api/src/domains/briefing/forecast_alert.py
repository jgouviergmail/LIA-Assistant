"""The forecast alert: the next notable change of weather a reader accepts.

Read by the dashboard's weather card (« rain at 15:00 ») and by the weather
routines (``infrastructure/scheduler/condition_evaluators``), each with its own
rule. Pure: no I/O.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

from src.domains.briefing.constants import BRIEFING_FORECAST_ALERT_HORIZON_HOURS
from src.domains.briefing.schemas import ForecastAlert, ForecastAlertKind

# Map the notable condition codes (OWM "main" vocabulary) to ForecastAlertKind enum
# values. Centralized so both detection and tests rely on a single source.
_FORECAST_ALERT_KIND_BY_OWM_MAIN: dict[str, ForecastAlertKind] = {
    "Rain": ForecastAlertKind.RAIN,
    "Thunderstorm": ForecastAlertKind.THUNDERSTORM,
    "Snow": ForecastAlertKind.SNOW,
    "Drizzle": ForecastAlertKind.DRIZZLE,
}


@dataclass(frozen=True, slots=True)
class ForecastAlertRule:
    """What counts as a notable change of weather, for one reader.

    Attributes:
        horizon: How far ahead of ``now`` a change may be due (inclusive).
        kinds: The kinds the reader watches. Already FALLING now, one of them
            is no change; falling now, another kind is no obstacle.
        min_precipitation_percent: When set, a slot counts only when its
            precipitation probability is STRICTLY above it — a slot with no
            readable probability never does. ``None`` = the condition alone.
    """

    horizon: timedelta
    kinds: frozenset[ForecastAlertKind] = frozenset(ForecastAlertKind)
    min_precipitation_percent: int | None = None


#: The card's rule: every kind, its documented 24 hours, no probability floor.
BRIEFING_CARD_ALERT_RULE: Final[ForecastAlertRule] = ForecastAlertRule(
    horizon=timedelta(hours=BRIEFING_FORECAST_ALERT_HORIZON_HOURS)
)


def detect_forecast_alert(
    *,
    current: dict[str, Any],
    forecast: dict[str, Any],
    user_tz: ZoneInfo,
    now: datetime,
    rule: ForecastAlertRule,
) -> ForecastAlert | None:
    """The first notable change the rule accepts, or ``None``.

    Reads the weather client's (OWM-shaped) data. A slot already under way (its
    start before ``now``) is stated from ``now``, never at an hour in the past.

    Args:
        current: Current weather response.
        forecast: Forecast response (hourly or 3-hour slots).
        user_tz: User timezone for the alert's local time.
        now: Reference instant (aware).
        rule: What counts, and how far ahead.

    Returns:
        The structured alert of the earliest accepted slot, or ``None``.
    """
    current_kind = _alert_kind(current)
    if current_kind is not None and current_kind in rule.kinds:
        return None  # already happening — no point alerting
    limit = now + rule.horizon
    accepted = (
        alert
        for entry in forecast.get("list", []) or []
        if (alert := _slot_alert(entry, rule=rule, now=now, limit=limit, user_tz=user_tz))
    )
    return min(accepted, key=lambda alert: alert.starts_at or now, default=None)


def _alert_kind(block: dict[str, Any]) -> ForecastAlertKind | None:
    """The alert kind of a current-weather or forecast block, if it has one."""
    weather_arr = block.get("weather", []) or []
    main = (weather_arr[0].get("main") if weather_arr else "") or ""
    return _FORECAST_ALERT_KIND_BY_OWM_MAIN.get(main)


def _slot_percent(entry: dict[str, Any]) -> int | None:
    """The slot's precipitation probability in percent (OWM ``pop`` is 0..1).

    Clamped like ``_first_forecast_pop``: a provider's out-of-range value must
    not fail the whole card on the alert's bounds; a non-finite one reads as
    unknown.
    """
    pop = entry.get("pop")
    if isinstance(pop, bool) or not isinstance(pop, int | float) or not math.isfinite(pop):
        return None
    return round(max(0.0, min(1.0, float(pop))) * 100)


def _slot_start(entry: dict[str, Any]) -> datetime | None:
    """The slot's start instant, or ``None`` when unreadable."""
    try:
        return datetime.fromtimestamp(int(entry["dt"]), tz=UTC)
    except KeyError, ValueError, TypeError, OSError, OverflowError:
        return None


def _slot_alert(
    entry: dict[str, Any],
    *,
    rule: ForecastAlertRule,
    now: datetime,
    limit: datetime,
    user_tz: ZoneInfo,
) -> ForecastAlert | None:
    """The alert one slot makes under the rule, or ``None``."""
    kind = _alert_kind(entry)
    if kind is None or kind not in rule.kinds:
        return None
    start = _slot_start(entry)
    if start is None or start > limit:
        return None
    percent = _slot_percent(entry)
    floor = rule.min_precipitation_percent
    if floor is not None and (percent is None or percent <= floor):
        return None
    shown = max(start, now)
    return ForecastAlert(
        kind=kind,
        time=shown.astimezone(user_tz).strftime("%H:%M"),
        starts_at=shown.astimezone(UTC),
        precipitation_percent=percent,
    )
