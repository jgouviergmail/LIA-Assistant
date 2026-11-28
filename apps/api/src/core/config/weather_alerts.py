"""Weather alerts configuration (owner request 2026-11-20).

The deployment ceiling of the weather alerts (``WEATHER_ALERTS_ENABLED``; the
operator's switch acts inside it, ``PlatformCapability.WEATHER_ALERTS``), how often
the sweep reads the places' weather, and how many rules a person keeps.

Defaults are imported from ``src.core.constants`` (the config layer never imports
a domain).
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

from src.core.constants import (
    WEATHER_ALERTS_MAX_RULES_DEFAULT,
    WEATHER_ALERTS_MAX_RULES_MAX,
    WEATHER_ALERTS_SWEEP_INTERVAL_MINUTES_DEFAULT,
    WEATHER_ALERTS_SWEEP_INTERVAL_MINUTES_MAX,
    WEATHER_ALERTS_SWEEP_INTERVAL_MINUTES_MIN,
)


class WeatherAlertsSettings(BaseSettings):
    """Env-overridable settings for the weather alerts."""

    weather_alerts_enabled: bool = Field(
        default=True,
        description=(
            "Deployment ceiling of the weather alerts (rules on the places' weather and "
            "the authorities' warnings, notified by a sweep)."
        ),
    )
    weather_alerts_sweep_interval_minutes: int = Field(
        default=WEATHER_ALERTS_SWEEP_INTERVAL_MINUTES_DEFAULT,
        ge=WEATHER_ALERTS_SWEEP_INTERVAL_MINUTES_MIN,
        le=WEATHER_ALERTS_SWEEP_INTERVAL_MINUTES_MAX,
        description="How often the sweep reads the weather of the people who turned alerts on.",
    )
    weather_alerts_max_rules: int = Field(
        default=WEATHER_ALERTS_MAX_RULES_DEFAULT,
        ge=1,
        le=WEATHER_ALERTS_MAX_RULES_MAX,
        description="How many weather alert rules one person keeps.",
    )
