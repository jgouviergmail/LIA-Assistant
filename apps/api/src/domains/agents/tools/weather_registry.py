"""The weather tools' results as registry items and model summaries.

Extracted from ``weather_tools`` (file-size ratchet): each function turns one
tool's formatted result (``weather_formatting``) into its ``UnifiedToolOutput``
— the registry items the cards draw and the model reads, and the localized
summary header. Pure: no I/O, no runtime state.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.core.i18n_v3 import V3Messages
from src.domains.agents.constants import CONTEXT_DOMAIN_WEATHER
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
    generate_registry_id,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.weather_environment_enrichment import environment_payload_fields
from src.domains.agents.tools.weather_fields import WEATHER_SOURCE

#: Readings of the current conditions a registry item carries when supplied.
_CURRENT_EXTRAS = (
    "wind_gust",
    "uv_index",
    "precipitation_probability",
    "thunderstorm_probability",
    "rain_amount",
    "snow_amount",
    "dew_point",
    "heat_index",
    "wind_chill",
    "temp_change_24h",
    "observation_time",
)
#: Readings of a forecast day a registry item carries when supplied.
_DAY_EXTRAS = (
    "night_description",
    "precipitation_probability",
    "thunderstorm_probability",
    "rain_amount",
    "snow_amount",
    "wind_speed",
    "wind_gust",
    "uv_index",
    "sunrise",
    "sunset",
)


def _location_label(location: dict[str, Any]) -> str:
    label = f"{location.get('name', 'Unknown')}"
    if location.get("country"):
        label += f", {location['country']}"
    return label


def _meta(tool_name: str) -> RegistryItemMeta:
    return RegistryItemMeta(
        source=WEATHER_SOURCE, domain=CONTEXT_DOMAIN_WEATHER, tool_name=tool_name
    )


def _official_alerts(data: dict[str, Any]) -> dict[str, Any]:
    """The official alerts the result carries, as a payload field (absent: none read)."""
    alerts = data.get("official_alerts")
    return {"official_alerts": alerts} if isinstance(alerts, dict) else {}


def failure_output(
    result: dict[str, Any], default_message: str, default_code: str
) -> UnifiedToolOutput:
    """A refused or failed weather call, its code kept."""
    return UnifiedToolOutput.failure(
        message=result.get("message", default_message),
        error_code=result.get("error_code", default_code),
        metadata={"status": "error", "error": result.get("error")},
    )


def current_output(result: dict[str, Any], language: str) -> UnifiedToolOutput:
    """The current conditions as one registry item and a localized summary."""
    data = result.get("data", {})
    location_info = data.get("location", {})
    weather_info = data.get("weather", {})
    wind_info = weather_info.get("wind", {})
    location_str = _location_label(location_info)
    item_id = generate_registry_id(
        RegistryItemType.WEATHER,
        f"current_{location_info.get('name', 'unknown')}_{datetime.now(UTC).strftime('%Y%m%d')}",
    )
    registry_item = RegistryItem(
        id=item_id,
        type=RegistryItemType.WEATHER,
        payload={
            "location": location_info,
            "date": datetime.now(UTC).strftime("%Y-%m-%d"),
            "temperature": weather_info.get("temperature"),
            "description": weather_info.get("description"),
            "humidity": weather_info.get("humidity"),
            "wind_speed": wind_info.get("speed"),
            "wind_direction": wind_info.get("direction"),
            "pressure": weather_info.get("pressure"),
            "visibility": weather_info.get("visibility"),
            "clouds": weather_info.get("clouds"),
            "sunrise": weather_info.get("sunrise"),
            "sunset": weather_info.get("sunset"),
            "temp_min": weather_info.get("temp_min"),
            "temp_max": weather_info.get("temp_max"),
            "feels_like": weather_info.get("feels_like"),
            **{key: weather_info[key] for key in _CURRENT_EXTRAS if key in weather_info},
            "type": "current",
            "source": WEATHER_SOURCE,
            "icon": weather_info.get("icon"),
            "weather_main": weather_info.get("weather_main"),
            **environment_payload_fields(data),
            **_official_alerts(data),
        },
        meta=_meta("get_current_weather"),
    )
    summary = V3Messages.get_weather_summary_current(
        language,
        location=location_str,
        description=str(weather_info.get("description", "N/A")),
        temperature=str(weather_info.get("temperature", "N/A")),
        feels_like=str(weather_info.get("feels_like", "N/A")),
        temp_min=str(weather_info.get("temp_min", "N/A")),
        temp_max=str(weather_info.get("temp_max", "N/A")),
        wind_speed=str(wind_info.get("speed", "N/A")),
        wind_direction=str(wind_info.get("direction", "N/A")),
        humidity=str(weather_info.get("humidity", "N/A")),
        pressure=str(weather_info.get("pressure", "N/A")),
        visibility=str(weather_info.get("visibility", "N/A")),
        clouds=str(weather_info.get("clouds", "N/A")),
        sunrise=str(weather_info.get("sunrise") or "N/A"),
        sunset=str(weather_info.get("sunset") or "N/A"),
    )
    return UnifiedToolOutput.data_success(
        message=summary,
        registry_updates={item_id: registry_item},
        metadata={"location": location_str, "type": "current"},
    )


def forecast_output(result: dict[str, Any], language: str) -> UnifiedToolOutput:
    """The daily forecast: one registry item per day, a flat ``forecasts`` list."""
    data = result.get("data", {})
    location_info = data.get("location", {})
    daily_forecasts = data.get("daily", [])
    location_str = _location_label(location_info)
    registry_updates: dict[str, RegistryItem] = {}
    lines = []
    for idx, day in enumerate(daily_forecasts):
        date_str = day.get("date", f"day_{idx}")
        temp_info = day.get("temp", {})
        item_id = generate_registry_id(
            RegistryItemType.WEATHER,
            f"forecast_{location_info.get('name', 'unknown')}_{date_str}",
        )
        registry_updates[item_id] = RegistryItem(
            id=item_id,
            type=RegistryItemType.WEATHER,
            payload={
                "location": location_info,
                "date": date_str,
                "temp_min": temp_info.get("min", "N/A"),
                "temp_max": temp_info.get("max", "N/A"),
                "description": day.get("description", "N/A"),
                "icon": day.get("icon"),
                "weather_main": day.get("weather_main"),
                **{key: day[key] for key in _DAY_EXTRAS if key in day},
                "type": "forecast",
                "source": WEATHER_SOURCE,
                "timezone": data.get("timezone"),
                # Today's air quality / pollen and the official alerts ride on
                # the FIRST day only: repeating them on every day would state a
                # measurement, or a warning, once per day it was never issued for.
                **(environment_payload_fields(data) | _official_alerts(data) if idx == 0 else {}),
            },
            meta=_meta("get_weather_forecast"),
        )
        # ISO date for the model; display formatting is the cards'.
        lines.append(
            f"{date_str}: {day.get('description', 'N/A')}, "
            f"{temp_info.get('min', 'N/A')}/{temp_info.get('max', 'N/A')}"
        )
    summary = V3Messages.get_weather_summary_forecast(language, location_str, len(daily_forecasts))
    summary += "\n" + "\n".join(f"- {line}" for line in lines)
    # Exposed via structured_data so a skill script consumes them through
    # $steps.<step_id>.forecasts in a deterministic plan_template (B1 hybrid skills).
    structured_forecasts = [
        {
            "date": day.get("date"),
            "description": day.get("description"),
            "temp_min": day.get("temp", {}).get("min"),
            "temp_max": day.get("temp", {}).get("max"),
            **{key: day[key] for key in _DAY_EXTRAS if key in day},
        }
        for day in daily_forecasts
    ]
    return UnifiedToolOutput.data_success(
        message=summary,
        registry_updates=registry_updates,
        structured_data={
            "location": {
                "name": location_info.get("name"),
                "country": location_info.get("country"),
                "display": location_str,
            },
            "forecasts": structured_forecasts,
            "days": len(daily_forecasts),
            # The count asked for: a window cut by the horizon is stated, not hidden.
            "requested_days": data.get("requested_days", len(daily_forecasts)),
            **_official_alerts(data),
        },
        metadata={"location": location_str, "type": "forecast", "days": len(daily_forecasts)},
    )


def hourly_output(result: dict[str, Any], language: str) -> UnifiedToolOutput:
    """The hourly forecast as ONE registry item grouping its entries."""
    data = result.get("data", {})
    location_info = data.get("location", {})
    hourly_forecasts = data.get("hourly", [])
    location_str = _location_label(location_info)
    # The day the entries cover (set by the tool): the requested day, else the
    # first entry's local day. Stamping « today » mislabelled every future day.
    covered_date = str(data.get("date") or datetime.now(UTC).strftime("%Y-%m-%d"))
    item_id = generate_registry_id(
        RegistryItemType.WEATHER, f"hourly_{location_info.get('name', 'unknown')}_{covered_date}"
    )
    registry_item = RegistryItem(
        id=item_id,
        type=RegistryItemType.WEATHER,
        payload={
            "location": location_info,
            "date": covered_date,
            "interval": data.get("interval", "3 hours"),
            "interval_hours": data.get("interval_hours", 3),
            "timezone": data.get("timezone", "UTC"),
            "hourly": hourly_forecasts,
            "type": "hourly",
            "source": WEATHER_SOURCE,
            **_official_alerts(data),
        },
        meta=_meta("get_hourly_forecast"),
    )
    # HH:MM of the LOCAL wall clock (datetime_text is already localized); same
    # slicing as the weather card, so the text the model quotes and the card
    # the person sees cannot diverge.
    preview = [
        f"{h.get('datetime_text', '').split(' ')[-1][:5] or 'N/A'}: "
        f"{h.get('temp', 'N/A')}, {h.get('description', 'N/A')}"
        for h in hourly_forecasts[:4]
    ]
    summary = V3Messages.get_weather_summary_hourly(
        language, location_str, covered_date, len(hourly_forecasts)
    )
    summary += "\n" + "\n".join(f"- {line}" for line in preview)
    if len(hourly_forecasts) > 4:
        summary += "\n- " + V3Messages.get_weather_summary_hourly_more(
            language, len(hourly_forecasts) - 4
        )
    return UnifiedToolOutput.data_success(
        message=summary,
        registry_updates={item_id: registry_item},
        metadata={"location": location_str, "type": "hourly", "entries": len(hourly_forecasts)},
    )
