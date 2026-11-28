"""Where a weather tool reads, and in which zone and language it answers.

Shared by the three weather tools (extracted from ``weather_tools``, file-size
ratchet): the point of a call — the person's own place, or a place they named,
geocoded once by Google — and the person's display timezone and language.
"""

from __future__ import annotations

from typing import Any, NamedTuple

import structlog

from src.core.i18n import _, resolve_language
from src.domains.connectors.clients.google_geocoding_helpers import forward_geocode
from src.domains.connectors.geocoding import resolve_city_name

logger = structlog.get_logger(__name__)


class WeatherPoint(NamedTuple):
    """Where a weather call reads, and whether that is the person's own place."""

    lat: float
    lon: float
    name: str
    country: str
    own: bool


async def weather_point(
    location: str | None,
    runtime: Any,
    user_message: str,
    language: str,
    resolved_event: str,
) -> WeatherPoint | dict[str, Any]:
    """The point a weather call serves, or the refusal owed when there is none.

    An absent or ``auto`` location is resolved from the person (consented
    position, last known, home — ``resolve_location``); anything else, or an
    ``auto`` nothing resolved, is geocoded by Google in the person's language.

    Args:
        location: The ``location`` argument as the call carried it.
        runtime: The tool runtime.
        user_message: The person's words, for location phrases (« at home »).
        language: The person's language.
        resolved_event: The log event naming the calling tool.

    Returns:
        The point, with a known address or the cached city of its coordinates, or
        the ``location_required``/``location_not_found`` result.
    """
    from src.domains.agents.tools.location_resolution import resolve_location

    if not location or location.lower() == "auto":
        resolved, fallback_msg = await resolve_location(runtime, user_message, language)
        if resolved:
            logger.info(resolved_event, source=resolved.source)
            name = resolved.address or await resolve_city_name(lat=resolved.lat, lon=resolved.lon)
            return WeatherPoint(resolved.lat, resolved.lon, name or "", "", own=True)
        if fallback_msg:
            return {"success": False, "error": "location_required", "message": fallback_msg}
    if not location:
        return {
            "success": False,
            "error": "location_required",
            "message": _("Please specify a city or enable geolocation.", language),
        }
    coords = await forward_geocode(location, language=language)
    if not coords:
        return {
            "success": False,
            "error": "location_not_found",
            "message": _("Unable to find location: {location}", language).format(location=location),
        }
    return WeatherPoint(*coords, own=False)


async def person_timezone_and_language(runtime: Any) -> tuple[str, str]:
    """The person's display timezone and language, read once per weather call.

    The provider's condition texts reach the person's card, so they follow the
    person's language like LIA's own words do: the weather tools publish no
    language parameter of their own (ADR-323) — the one they had was read only
    when the person's preferences could not be, and overridden otherwise.

    Args:
        runtime: The tool runtime, or None outside a run.

    Returns:
        ``(timezone, language)`` — UTC and the declared language when the
        preferences cannot be read.
    """
    from src.domains.agents.tools.runtime_helpers import get_user_preferences

    user_timezone, user_lang = "UTC", None
    if runtime:
        try:
            user_timezone, user_lang, _locale = await get_user_preferences(runtime)
        except Exception as e:
            logger.debug("user_preferences_fallback", error=str(e))
    return user_timezone, resolve_language(user_lang)
