"""The weather page's API contract: the person's place, read in full.

The dashboard's weather card is a glance; this page is the whole reading the
card summarises — the conditions with every measure, the next hours one by one,
the provider's days, the official alerts and the day's ephemerides. Every value
is the provider's own and every time is on the person's clock; a value the
provider did not give is ``None``, never a guessed zero. Labels are the
client's (``dashboard.weather_page.*``): the payload carries codes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.domains.briefing.schemas import CardStatus, OfficialAlertsData
from src.domains.shared.run_cost import RunCost

#: Where the place was read from (``EffectiveLocation.source``), a code the client names:
#: the person's fresh last known position, or their home address.
type PlaceSource = Literal["last_known", "home", "live"]


class LivePosition(BaseModel):
    """Where the browser says the person is, for ONE weather reading (owner 2026-12-14).

    Sent with the weather page's read when the browser's geolocation is on, as a chat turn
    sends its own: it wins over the stored places for that read and is never stored — the
    « Remember my last position » switch alone keeps a position.
    """

    model_config = ConfigDict(frozen=True)

    lat: float = Field(ge=-90, le=90, description="Latitude, degrees")
    lon: float = Field(ge=-180, le=180, description="Longitude, degrees")


class WeatherPagePlace(BaseModel):
    """The place the page reads."""

    model_config = ConfigDict(frozen=True)

    name: str | None = Field(None, description="Reverse-geocoded city name")
    source: PlaceSource = Field(..., description="Where the place comes from")


class WeatherPageNow(BaseModel):
    """The conditions now, every measure the provider gave."""

    model_config = ConfigDict(frozen=True)

    temperature_c: float | None = Field(None, description="Temperature, Celsius")
    feels_like_c: float | None = Field(None, description="Feels-like temperature, Celsius")
    condition_code: str = Field(..., description="OWM 'main' condition code")
    description: str = Field(..., description="The provider's words, in the person's language")
    is_day: bool = Field(True, description="Daylight at the place now")
    humidity_percent: float | None = Field(None, description="Relative humidity, %")
    dew_point_c: float | None = Field(None, description="Dew point, Celsius")
    pressure_hpa: float | None = Field(None, description="Mean sea-level pressure, hPa")
    visibility_km: float | None = Field(None, description="Visibility, km")
    uv_index: float | None = Field(None, description="UV index")
    cloud_cover_percent: float | None = Field(None, description="Cloud cover, %")
    wind_kmh: float | None = Field(None, description="Wind speed, km/h")
    gust_kmh: float | None = Field(None, description="Gusts, km/h")
    wind_degrees: float | None = Field(None, description="Where the wind blows FROM, degrees")
    wind_cardinal: str | None = Field(None, description="8-point compass CODE (N, NE, …)")
    precipitation_percent: int | None = Field(None, description="Chance of rain now, %")
    rain_last_hour_mm: float | None = Field(None, description="Rain of the last hour, mm")
    thunderstorm_percent: int | None = Field(None, description="Chance of thunderstorm, %")
    wind_chill_c: float | None = Field(None, description="Wind chill, Celsius")
    heat_index_c: float | None = Field(None, description="Heat index, Celsius")
    change_24h_c: float | None = Field(None, description="Temperature change over 24 hours")
    precipitation_24h_mm: float | None = Field(
        None, description="Precipitation of the last 24 hours, mm (liquid equivalent)"
    )


class WeatherPageToday(BaseModel):
    """The provider's summary of the place's today."""

    model_config = ConfigDict(frozen=True)

    temp_min_c: float | None = Field(None, description="Today's low, Celsius")
    temp_max_c: float | None = Field(None, description="Today's high, Celsius")
    sunrise_local: str | None = Field(None, description="Sunrise, 'HH:MM' local")
    sunset_local: str | None = Field(None, description="Sunset, 'HH:MM' local")
    moon_phase: str | None = Field(None, description="Moon phase code ('waxing_crescent', …)")


class WeatherPageHour(BaseModel):
    """One forecast hour."""

    model_config = ConfigDict(frozen=True)

    starts_at: datetime = Field(..., description="Start instant (UTC)")
    time_local: str = Field(..., description="Start, 'HH:MM' local")
    temperature_c: float = Field(..., description="Temperature, Celsius")
    feels_like_c: float | None = Field(None, description="Feels-like temperature, Celsius")
    condition_code: str = Field(..., description="OWM 'main' condition code")
    description: str = Field("", description="The provider's words, in the person's language")
    is_day: bool = Field(True, description="Daylight at the place during the hour")
    precipitation_percent: int | None = Field(None, ge=0, le=100, description="Chance of rain, %")
    wind_kmh: float | None = Field(None, description="Wind speed, km/h")


class WeatherPageDay(BaseModel):
    """One provider day: its daytime condition, its range, its chances, its sun."""

    model_config = ConfigDict(frozen=True)

    date_iso: str = Field(..., description="The place's local date, 'YYYY-MM-DD'")
    temp_min_c: float = Field(..., description="The provider day's low, Celsius")
    temp_max_c: float = Field(..., description="The provider day's high, Celsius")
    condition_code: str = Field(..., description="OWM 'main' code of the daytime half")
    description: str = Field("", description="The provider's words for that half")
    precipitation_percent: int | None = Field(
        None, ge=0, le=100, description="The higher chance of rain of the two halves, %"
    )
    thunderstorm_percent: int | None = Field(
        None, ge=0, le=100, description="The higher chance of thunderstorm of the two halves, %"
    )
    sunrise_local: str | None = Field(None, description="Sunrise, 'HH:MM' on the person's clock")
    sunset_local: str | None = Field(None, description="Sunset, 'HH:MM' on the person's clock")


class WeatherPageData(BaseModel):
    """The whole reading of the person's place."""

    model_config = ConfigDict(frozen=True)

    place: WeatherPagePlace
    today_iso: str = Field(..., description="The person's local date, 'YYYY-MM-DD'")
    now: WeatherPageNow
    today: WeatherPageToday
    hours: list[WeatherPageHour] = Field(default_factory=list)
    days: list[WeatherPageDay] = Field(default_factory=list)
    official_alerts: OfficialAlertsData


class WeatherReading[T](BaseModel):
    """A weather reading, with its status and the instant of the attempt."""

    model_config = ConfigDict(frozen=True)

    status: CardStatus = Field(..., description="ok, not_configured or error")
    error_code: str | None = Field(None, description="Stable code of a missing reading")
    generated_at: datetime = Field(..., description="When the reading was made (UTC)")
    data: T | None = Field(None, description="The reading, when available")
    cost: RunCost | None = Field(
        None, description="What the act cost the platform; absent when nothing was read"
    )


class WeatherPageResponse(WeatherReading[WeatherPageData]):
    """The weather page's full reading."""


class WeatherDaysData(BaseModel):
    """The provider's days at the person's place, for a screen that shows them beside its own.

    The page's days and place, nothing else: the agenda draws a day's glyph, range
    and chance of rain on the agenda day of the same date (2026-11-26).
    """

    model_config = ConfigDict(frozen=True)

    place: WeatherPagePlace = Field(..., description="The place the days were read for")
    days: list[WeatherPageDay] = Field(
        default_factory=list, description="The provider's days, from the place's current day"
    )


class WeatherDaysResponse(WeatherReading[WeatherDaysData]):
    """The provider's days alone (the agenda's weather)."""


class OfficialAlertsPageData(BaseModel):
    """The official warnings for the person's effective weather location."""

    model_config = ConfigDict(frozen=True)

    today_iso: str = Field(description="The person's local date, YYYY-MM-DD")
    source: PlaceSource = Field(description="Where the place comes from")
    official_alerts: OfficialAlertsData = Field(description="The authorities' warnings")


class OfficialAlertsPageResponse(WeatherReading[OfficialAlertsPageData]):
    """The Alerts hub's official weather reading."""
