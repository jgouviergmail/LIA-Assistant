"""Authored provider attributions; no branding or links taken from raw payloads."""

from collections.abc import Mapping

GOOGLE_MAPS_ATTRIBUTION = '<span class="lia-google-attribution" translate="no">Google Maps</span>'


def weather_attribution(data: Mapping[str, object]) -> str:
    """The source line a weather card ends on: none for Google's data.

    The owner had the Google mention removed from weather cards on 2026-11-25
    (ADR-332), knowing the provider's terms ask for it.
    """
    if data.get("source") == "openweathermap":
        # A record from before the provider's retirement (2026-11-20): it keeps
        # the attribution of the data it shows.
        return '<div class="lia-card__source"><span translate="no">OpenWeatherMap</span></div>'
    return ""
