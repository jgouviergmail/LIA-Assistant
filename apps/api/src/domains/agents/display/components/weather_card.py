"""
WeatherCard Component - Modern Weather Display v3.0.

Renders weather data with:
- Wrapper for assistant comment + suggested actions
- Visual weather icons (complete mapping)
- Current conditions, forecasts, and hourly
- The authorities' official alerts at the head of the card
- Collapsible extended details, as a grid of tiles
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from contextlib import suppress
from functools import partial
from typing import Any
from urllib.parse import quote_plus

from src.core.geo_utils import WIND_CARDINAL_CODES, wind_deg_to_cardinal
from src.core.i18n import resolve_language
from src.core.i18n_cards import card_label
from src.core.i18n_v3 import V3Messages
from src.domains.agents.constants import CONTEXT_DOMAIN_WEATHER
from src.domains.agents.display.components.base import (
    BaseComponent,
    RenderContext,
    escape_html,
    format_full_date,
    render_collapsible,
    render_d_item,
    wrap_with_response,
)
from src.domains.agents.display.components.environment_row import (
    air_quality_text,
    pollen_text,
)
from src.domains.agents.display.components.source_attribution import weather_attribution
from src.domains.agents.display.components.weather_alerts_banner import official_alerts_banner
from src.domains.agents.display.components.weather_bands import aqi_band
from src.domains.agents.display.components.weather_collection import prepare_weather_items
from src.domains.agents.display.components.weather_details import (
    temperature_range,
    weather_detail_grid,
)
from src.domains.agents.display.components.weather_series import render_weather_series
from src.domains.agents.display.icons import Icons, icon
from src.domains.agents.display.values import first_present, scalar_text


class WeatherCard(BaseComponent):
    """
    Modern weather card component v3.0.

    Design:
    - Response wrapper with assistant comment zone + actions zone
    - Large temperature display with animated icon
    - Feels-like, humidity, wind in compact grid
    - The official alerts in force or announced, at the head of the card
    - Collapsible extended details as a grid of tiles (UV, pressure, sun times...)
    - Multi-day forecast strip
    - Hourly forecast (desktop)
    """

    # Complete weather condition to icon/class mapping
    # icon_name is a Material Symbols icon name
    WEATHER_ICONS: dict[str, tuple[str, str]] = {
        # Clear/Sunny conditions (EN + FR + DE + ES + IT)
        "clear": (Icons.SUNNY, "sunny"),
        "sunny": (Icons.SUNNY, "sunny"),
        "clear sky": (Icons.SUNNY, "sunny"),
        "fine": (Icons.SUNNY, "sunny"),
        "fair": (Icons.SUNNY, "sunny"),
        "ciel dégagé": (Icons.SUNNY, "sunny"),
        "ciel clair": (Icons.SUNNY, "sunny"),
        "ensoleillé": (Icons.SUNNY, "sunny"),
        "dégagé": (Icons.SUNNY, "sunny"),
        # Partly cloudy (EN + FR)
        "partly cloudy": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "partly_cloudy": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "few clouds": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "scattered clouds": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "mostly sunny": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "mostly clear": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "partiellement nuageux": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "partiellement couvert": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "éclaircies": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        # Cloudy conditions (EN + FR)
        "clouds": (Icons.CLOUDY, "cloudy"),
        "cloudy": (Icons.CLOUDY, "cloudy"),
        "broken clouds": (Icons.CLOUDY, "cloudy"),
        "overcast": (Icons.CLOUDY, "overcast"),
        "overcast clouds": (Icons.CLOUDY, "overcast"),
        "mostly cloudy": (Icons.CLOUDY, "cloudy"),
        "nuageux": (Icons.CLOUDY, "cloudy"),
        "couvert": (Icons.CLOUDY, "overcast"),
        "très nuageux": (Icons.CLOUDY, "overcast"),
        # Rain conditions (EN + FR)
        "rain": (Icons.RAINY, "rainy"),
        "light rain": (Icons.RAINY, "light-rain"),
        "moderate rain": (Icons.RAINY, "rainy"),
        "heavy rain": (Icons.RAINY, "heavy-rain"),
        "shower rain": (Icons.RAINY, "rainy"),
        "showers": (Icons.RAINY, "rainy"),
        "drizzle": (Icons.RAINY, "drizzle"),
        "light drizzle": (Icons.RAINY, "drizzle"),
        "patchy rain": (Icons.RAINY, "light-rain"),
        "pluie": (Icons.RAINY, "rainy"),
        "pluie légère": (Icons.RAINY, "light-rain"),
        "pluie modérée": (Icons.RAINY, "rainy"),
        "pluie forte": (Icons.RAINY, "heavy-rain"),
        "bruine": (Icons.RAINY, "drizzle"),
        "averses": (Icons.RAINY, "rainy"),
        # Thunderstorm (EN + FR)
        "thunderstorm": (Icons.STORMY, "stormy"),
        "orage": (Icons.STORMY, "stormy"),
        "orageux": (Icons.STORMY, "stormy"),
        "thunder": (Icons.STORMY, "stormy"),
        "storm": (Icons.STORMY, "stormy"),
        "thundery": (Icons.STORMY, "stormy"),
        "lightning": (Icons.STORMY, "stormy"),
        # Snow conditions (EN + FR)
        "snow": (Icons.SNOWY, "snowy"),
        "neige": (Icons.SNOWY, "snowy"),
        "neige légère": (Icons.SNOWY, "light-snow"),
        "neige forte": (Icons.SNOWY, "heavy-snow"),
        "light snow": (Icons.SNOWY, "light-snow"),
        "heavy snow": (Icons.SNOWY, "heavy-snow"),
        "sleet": (Icons.SNOWY, "sleet"),
        "freezing rain": (Icons.SNOWY, "sleet"),
        "blizzard": (Icons.SNOWY, "blizzard"),
        "flurries": (Icons.SNOWY, "light-snow"),
        # Fog/Mist conditions (EN + FR)
        "mist": (Icons.FOGGY, "misty"),
        "brouillard": (Icons.FOGGY, "foggy"),
        "brume": (Icons.FOGGY, "misty"),
        "fog": (Icons.FOGGY, "foggy"),
        "haze": (Icons.FOGGY, "hazy"),
        "smoke": (Icons.FOGGY, "smoky"),
        "dust": (Icons.FOGGY, "dusty"),
        "sand": (Icons.FOGGY, "dusty"),
        # Wind conditions
        "windy": (Icons.WIND, "windy"),
        "breezy": (Icons.WIND, "breezy"),
        "gust": (Icons.WIND, "gusty"),
        # Night conditions (for future night mode support)
        "clear night": ("dark_mode", "clear-night"),
        "night": ("dark_mode", "night"),
        # Extreme conditions
        "tornado": (Icons.STORMY, "tornado"),
        "hurricane": (Icons.STORMY, "hurricane"),
        "tropical storm": (Icons.STORMY, "tropical-storm"),
    }

    # The weather client normalizes to the OWM code contract, independent of localized prose.
    # https://openweathermap.org/api/weather-conditions
    PROVIDER_ICONS: dict[str, tuple[str, str]] = {
        "01": (Icons.SUNNY, "sunny"),
        "02": (Icons.PARTLY_CLOUDY, "partly-cloudy"),
        "03": (Icons.CLOUDY, "cloudy"),
        "04": (Icons.CLOUDY, "overcast"),
        "09": (Icons.RAINY, "rainy"),
        "10": (Icons.RAINY, "rainy"),
        "11": (Icons.STORMY, "stormy"),
        "13": (Icons.SNOWY, "snowy"),
        "50": (Icons.FOGGY, "foggy"),
    }

    #: The visuals the tables above do not hold: the provider's own night codes
    #: (« 01n », « 02n ») and a reading nobody can classify.
    CLEAR_NIGHT_VISUAL: tuple[str, str] = (Icons.CLEAR_NIGHT, "clear-night")
    PARTLY_CLOUDY_NIGHT_VISUAL: tuple[str, str] = (Icons.PARTLY_CLOUDY_NIGHT, "partly-cloudy-night")
    DEFAULT_VISUAL: tuple[str, str] = (Icons.CLOUDY, "default")

    def prepare_items(self, items: Sequence[object], ctx: RenderContext) -> list[object]:
        return prepare_weather_items(items)

    def render(
        self,
        data: dict[str, Any],
        ctx: RenderContext,
        assistant_comment: str | None = None,
        suggested_actions: list[dict[str, str]] | None = None,
        with_wrapper: bool = True,
        is_first_item: bool = True,
        is_last_item: bool = True,
    ) -> str:
        """
        Render weather as modern card with wrapper.

        Args:
            data: Weather data from API
            ctx: Render context (viewport, language, timezone)
            assistant_comment: Optional comment from assistant above card
            suggested_actions: Optional action buttons below card
            is_first_item: If True, add top separator (for list rendering)
            is_last_item: If True, add bottom separator (for list rendering)
            with_wrapper: Whether to wrap with response zones

        Returns:
            HTML string for the weather card
        """
        weather_type = data.get("type", "current")

        # Build default actions if not provided
        if suggested_actions is None:
            suggested_actions = self._build_default_actions(data, ctx)

        # Render based on type
        if weather_type == "forecast" and "forecasts" in data:
            # Multi-day forecast (consolidated list)
            card_html = self._render_forecast(data, ctx)
        elif weather_type == "hourly" and "hourly" in data:
            card_html = self._render_hourly(data, ctx)
        else:
            card_html = self._render_current(data, ctx)

        # Wrap with response zones if requested
        if with_wrapper:
            return wrap_with_response(
                card_html=card_html,
                assistant_comment=assistant_comment,
                suggested_actions=suggested_actions,
                domain=CONTEXT_DOMAIN_WEATHER,
                with_top_separator=is_first_item,
                with_bottom_separator=is_last_item,
            )
        return card_html

    def _build_default_actions(
        self, data: dict[str, Any], ctx: RenderContext
    ) -> list[dict[str, str]]:
        """The forecast search, in the reader's words for « weather ».

        The query is URL-encoded once; the link renderer escapes the attribute
        (an HTML-escaped name in a URL searched for « &amp; »).
        """
        query = " ".join(
            part
            for part in (card_label("weather_search_query", ctx.language), self._get_location(data))
            if part
        )
        return [
            {
                "icon": Icons.DATE_RANGE,
                "label": V3Messages.get_forecast(ctx.language),
                "url": f"https://www.google.com/search?q={quote_plus(query)}",
            }
        ]

    def _render_current(
        self, data: dict[str, Any], ctx: RenderContext, *, panel: bool = False
    ) -> str:
        """Render current weather with all details."""
        location = self._get_location(data)
        # Support both current weather (temperature/temp) and forecast items (temp_day/temp_max)
        temp = self._format_temperature(
            first_present(data, "temperature", "temp", "temp_day", "temp_max")
        )
        feels_like = self._format_temperature(data.get("feels_like", ""))
        description = scalar_text(data.get("description"))
        humidity = scalar_text(data.get("humidity"))
        wind = scalar_text(data.get("wind_speed"))
        wind_dir = self._format_wind_direction(data.get("wind_direction", ""), ctx.language)

        # Extract and format date
        date_str = self._get_date(data, ctx)

        icon_name, weather_class = self._visual_for_reading(data)
        nested_class = self._nested_class(ctx)

        # Detect forecast vs current weather for stat display
        is_forecast = data.get("type") == "forecast"

        # i18n labels
        humidity_label = V3Messages.get_humidity(ctx.language)
        wind_label = V3Messages.get_wind(ctx.language)

        # First stat: feels_like for current weather, temp range for forecast
        if is_forecast:
            first_stat_label = V3Messages.get_temp_range(ctx.language)
            temp_min = self._format_temperature(data.get("temp_min", ""))
            temp_max = self._format_temperature(data.get("temp_max", ""))
            first_stat_value = escape_html(temperature_range(temp_min, temp_max)) or "-"
            first_stat_icon = Icons.TEMPERATURE
        else:
            first_stat_label = V3Messages.get_feels_like(ctx.language)
            first_stat_value = escape_html(feels_like) if feels_like else "-"
            first_stat_icon = Icons.TEMPERATURE

        # Collapsible extended details for all viewports
        collapsible_html = self._render_extended_details(data, ctx)

        # Unified layout for ALL viewports - CSS handles responsive differences
        # Date and location for the right section
        date_html = (
            f'<div class="lia-weather__date">{escape_html(date_str)}</div>' if date_str else ""
        )
        location_html = (
            f'<div class="lia-weather__city">{escape_html(location)}</div>' if location else ""
        )

        # Wind text (value only, label handled by CSS)
        wind_text = (
            f"{escape_html(wind)} {escape_html(wind_dir)}" if wind_dir else escape_html(wind)
        )

        card_class = "lia-weather-reading" if panel else "lia-card"
        # A reading of its own opens on the authorities' alerts; a slot's panel
        # inside a series stays a reading (the series states the alerts once).
        alerts_html = "" if panel else official_alerts_banner(data.get("official_alerts"), ctx)
        return f"""<div class="{card_class} lia-weather lia-weather--{weather_class} {nested_class}">
{alerts_html}
<div class="lia-weather__layout">
<div class="lia-weather__left">
<span class="lia-weather__icon">{icon(icon_name)}</span>
<span class="lia-weather__temp">{escape_html(temp)}</span>
<div class="lia-weather__desc">{escape_html(description)}</div>
</div>
<div class="lia-weather__right">
{date_html}
{location_html}
{self._environment_strip(data, ctx)}
</div>
</div>
<div class="lia-weather__stats">
<div class="lia-weather__stat">
<span class="lia-weather__stat-icon">{icon(first_stat_icon)}</span>
<span class="lia-weather__stat-label">{escape_html(first_stat_label)}</span>
<span class="lia-weather__stat-value">{first_stat_value}</span>
</div>
<div class="lia-weather__stat">
<span class="lia-weather__stat-icon">{icon(Icons.HUMIDITY)}</span>
<span class="lia-weather__stat-label">{escape_html(humidity_label)}</span>
<span class="lia-weather__stat-value">{escape_html(humidity) if humidity else '-'}</span>
</div>
<div class="lia-weather__stat">
<span class="lia-weather__stat-icon">{icon(Icons.WIND)}</span>
<span class="lia-weather__stat-label">{escape_html(wind_label)}</span>
<span class="lia-weather__stat-value">{wind_text if wind else '-'}</span>
</div>
</div>
{collapsible_html}
{weather_attribution(data)}
</div>"""

    def _render_extended_details(self, data: dict[str, Any], ctx: RenderContext) -> str:
        """The supplied supplementary readings, folded behind « See more » as a grid of tiles.

        A current reading states its day's range there; a forecast day already
        shows it among its main stats.
        """
        span = ""
        if data.get("type") != "forecast":
            span = temperature_range(
                self._format_temperature(data.get("temp_min", "")),
                self._format_temperature(data.get("temp_max", "")),
            )
        grid = weather_detail_grid(data, ctx, temperature_span=span)
        return render_collapsible(
            trigger_text=V3Messages.get_see_more(ctx.language),
            content_html=grid,
            initially_open=False,
            with_separator=True,
        )

    def _render_forecast(self, data: dict[str, Any], ctx: RenderContext) -> str:
        """Render every supplied slot with local details and comparison."""
        return render_weather_series(
            data,
            ctx,
            hourly=False,
            location=self._get_location(data),
            nested_class=self._nested_class(ctx),
            format_temperature=self._format_temperature,
            visual=self._visual_for_reading,
            render_detail=partial(self._render_current, panel=True),
            environment_html=self._environment_strip(data, ctx),
        )

    def _render_hourly(self, data: dict[str, Any], ctx: RenderContext) -> str:
        """Render every supplied slot with local details and comparison."""
        return render_weather_series(
            data,
            ctx,
            hourly=True,
            location=self._get_location(data),
            nested_class=self._nested_class(ctx),
            format_temperature=self._format_temperature,
            visual=self._visual_for_reading,
            render_detail=partial(self._render_current, panel=True),
            environment_html=self._environment_strip(data, ctx),
        )

    # Generic location names to filter out (not useful to display)
    GENERIC_LOCATIONS: frozenset[str] = frozenset(
        {
            "current location",
            "position actuelle",
            "ma position",
            "your location",
            "votre position",
            "ta position",
            "ubicación actual",
            "aktuelle position",
            "posizione attuale",
        }
    )

    def _get_location(self, data: Mapping[str, object]) -> str:
        """Extract location name from weather data, filtering generic names."""
        loc = data.get("location", {})
        if isinstance(loc, dict):
            # Prefer city/name
            city = scalar_text(first_present(loc, "city", "name", "locality"))
            if city and city.lower() not in self.GENERIC_LOCATIONS:
                return city
            # Fall back to address components
            region = scalar_text(first_present(loc, "region", "country"))
            if region and region.lower() not in self.GENERIC_LOCATIONS:
                return region
            return ""
        # Handle string location
        if isinstance(loc, str) and loc.lower() not in self.GENERIC_LOCATIONS:
            return loc
        return ""

    def _get_date(self, data: dict, ctx: RenderContext) -> str:
        """Extract and format date from weather data, defaults to today."""
        # Try various date fields - prefer parseable formats over pre-formatted
        date_raw = (
            data.get("datetime")
            or data.get("date")
            or data.get("observation_time")
            or data.get("timestamp")
            or data.get("date_formatted")
            or ""
        )

        # Default to "Aujourd'hui" / "Today" if no date provided
        if not date_raw:
            return V3Messages.get_today(ctx.language)

        # Always format using user's locale settings
        return format_full_date(date_raw, ctx.language, ctx.timezone)

    def _format_temperature(self, temp: Any) -> str:
        """Format temperature as rounded integer."""
        if isinstance(temp, dict):
            return self._format_temperature_dict(temp)
        temp_str = scalar_text(temp)
        if not temp_str:
            return ""
        # Extract numeric part and round
        with suppress(ValueError, TypeError):
            # Remove unit suffix if present (e.g., "12.5°C" -> "12.5")
            import re

            match = re.match(r"(-?\d+\.?\d*)", temp_str.replace(",", "."))
            if match:
                value = float(match.group(1))
                rounded = round(value)
                # Preserve unit if present
                unit = temp_str[len(match.group(0)) :].strip()
                return f"{rounded}{unit}" if unit else f"{rounded}°C"
        return temp_str

    def _format_temperature_dict(self, temp: dict[str, Any]) -> str:
        """Resolve a temperature range independently of scalar rounding."""
        if "avg" in temp:
            return self._format_temperature(temp["avg"])
        if "min" in temp and "max" in temp:
            low = self._extract_numeric_temp(temp["min"])
            high = self._extract_numeric_temp(temp["max"])
            if low is not None and high is not None:
                low_unit = "°F" if scalar_text(temp["min"]).endswith("°F") else "°C"
                high_unit = "°F" if scalar_text(temp["max"]).endswith("°F") else "°C"
                if low_unit == high_unit:
                    return f"{round((low + high) / 2)}{low_unit}"
        return self._format_temperature(first_present(temp, "max", "min"))

    def _extract_numeric_temp(self, temp_str: str) -> float | None:
        """Extract numeric value from temperature string."""
        if not temp_str:
            return None
        with suppress(ValueError, TypeError):
            import re

            match = re.match(r"(-?\d+\.?\d*)", str(temp_str).replace(",", "."))
            if match:
                return float(match.group(1))
        return None

    def _format_wind_direction(self, direction: Any, language: str | None = None) -> str:
        """Format a provider wind direction as a localized compass point.

        The provider field is built as ``f"{wind.get('deg', 'N/A')}°"``
        (``agents/tools/weather_formatting.py``), so a missing bearing arrives
        as the literal ``"N/A°"``. Letter extraction used to read the leading
        "N" out of it and print North — a fabricated bearing on a card the user
        reads as fact. Anything that is not a bearing or a known compass code
        now renders blank.

        Args:
            direction: Raw provider value (degrees string, or a compass code).
            language: User language for the localized abbreviation.

        Returns:
            Localized compass abbreviation, or ``""`` when unreadable.
        """
        language = resolve_language(language)
        if not scalar_text(direction):
            return ""
        dir_str = str(direction).strip()

        # Bearing in degrees, with or without the degree sign.
        match = re.match(r"^(\d+\.?\d*)°?$", dir_str)
        if match:
            return self._angle_to_cardinal(float(match.group(1)), language)

        # Already a canonical compass code (what the briefing ships).
        code = dir_str.upper()
        if code in WIND_CARDINAL_CODES:
            return V3Messages.get_wind_cardinal(code, language)

        return ""

    def _angle_to_cardinal(self, angle: float, language: str | None = None) -> str:
        """Convert a bearing in degrees to its localized compass abbreviation."""
        code = wind_deg_to_cardinal(angle)
        return V3Messages.get_wind_cardinal(code, resolve_language(language)) if code else ""

    def _visual_for_reading(self, data: Mapping[str, object]) -> tuple[str, str]:
        """Use stable provider conditions, including its own day/night observation."""
        main = scalar_text(data.get("weather_main")).casefold()
        # OWM groups squalls and tornadoes under 50; Google WINDY also maps to
        # 50. The canonical main condition distinguishes them from fog/haze.
        if main == "squall":
            return self.WEATHER_ICONS["windy"]
        if main == "tornado":
            return self.WEATHER_ICONS["tornado"]
        code = scalar_text(data.get("icon")).strip().lower()
        if re.fullmatch(r"\d{2}[dn]", code) and code[:2] in self.PROVIDER_ICONS:
            if code == "01n":
                return self.CLEAR_NIGHT_VISUAL
            if code == "02n":
                return self.PARTLY_CLOUDY_NIGHT_VISUAL
            return self.PROVIDER_ICONS[code[:2]]
        if main in self.WEATHER_ICONS:
            return self.WEATHER_ICONS[main]
        return self._get_weather_visual(scalar_text(data.get("description")))

    def _get_weather_visual(self, description: str) -> tuple[str, str]:
        """Get icon name and CSS class for weather description."""
        if not description:
            return self.DEFAULT_VISUAL

        desc_lower = description.lower()

        # First try exact match
        if desc_lower in self.WEATHER_ICONS:
            return self.WEATHER_ICONS[desc_lower]

        # A compound legacy condition must keep its storm/snow signal even
        # when it also mentions rain. Provider-backed data uses codes above.
        if any(
            word in desc_lower for word in ("thunder", "orage", "lightning", "tornado", "hurricane")
        ):
            return self.WEATHER_ICONS["thunderstorm"]
        if any(
            word in desc_lower
            for word in ("snow", "neige", "sleet", "freezing rain", "blizzard", "flurries")
        ):
            return self.WEATHER_ICONS["snow"]
        # Prefer a qualified condition (e.g. mostly cloudy) over a generic word.
        for key in sorted(self.WEATHER_ICONS, key=len, reverse=True):
            if key in desc_lower:
                return self.WEATHER_ICONS[key]

        return self.DEFAULT_VISUAL

    def _pollen_row(self, data: dict[str, Any], language: str) -> str:
        """In-season pollen line (shared renderer)."""
        return pollen_text(data, language)

    def _environment_strip(self, data: dict[str, Any], ctx: RenderContext) -> str:
        """Show supplied air quality and pollen without opening extra details."""
        rows = [
            (Icons.WIND, self._air_quality_row(data, ctx.language)),
            ("allergy", self._pollen_row(data, ctx.language)),
        ]
        items = "\n".join(render_d_item(symbol, row) for symbol, row in rows if row)
        if not items:
            return ""
        return f'<div class="lia-weather__environment">{items}</div>'

    def _air_quality_row(self, data: dict[str, Any], language: str) -> str:
        """Air-quality detail line (shared renderer + the legacy EPA bands).

        ``aqi_band`` stays the fallback for LEGACY numeric payloads that carry
        no provider category — the enrichment always ships one.
        """
        return air_quality_text(data, language, fallback_label=aqi_band)


#: Every condition class a weather card can carry (``lia-weather--<class>``). The
#: sheet gives each its colour (``--lia-weather-condition-color``), read by the
#: card's wash and its glyph's disc (ADR-332 amendment of 2026-12-12): a guard
#: holds the sheet's colour table equal to this set, both ways.
WEATHER_CONDITION_CLASSES: frozenset[str] = frozenset(
    condition
    for _icon, condition in (
        *WeatherCard.WEATHER_ICONS.values(),
        *WeatherCard.PROVIDER_ICONS.values(),
        WeatherCard.CLEAR_NIGHT_VISUAL,
        WeatherCard.PARTLY_CLOUDY_NIGHT_VISUAL,
        WeatherCard.DEFAULT_VISUAL,
    )
)
