"""Supplementary supplied weather readings, laid out as tiles, independent of series layout.

Each reading is a TILE: its glyph, its name and its value (the UV index also
gives its band). The tiles form a description list the stylesheet lays out as a
grid: two columns on a phone, as many as the card has room for elsewhere. A
tile exists only for a value the provider supplied: a missing reading is
absent, never a zero.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from src.core.i18n_cards import card_label
from src.core.i18n_v3 import V3Messages
from src.core.time_utils import parse_rfc3339
from src.domains.agents.display.components.base import (
    RenderContext,
    escape_html,
    format_full_date,
    format_time,
)
from src.domains.agents.display.components.weather_bands import uv_band
from src.domains.agents.display.icons import Icons, icon
from src.domains.agents.display.values import first_present, scalar_text


def temperature_range(low: str, high: str) -> str:
    """Keep each known bound in its position without inventing its counterpart."""
    return f"{low or '—'} / {high or '—'}" if low or high else ""


@dataclass(frozen=True, slots=True)
class _Tile:
    """One reading: its glyph, its name, its value and an optional band."""

    symbol: str
    label: str
    value: str
    band: str = ""
    wide: bool = False


_Field = tuple[str, str, object, Callable[[object], str]]


def _percent(value: object) -> str:
    text = scalar_text(value)
    return f"{text}%" if text else ""


def _tiles(fields: list[_Field]) -> list[_Tile]:
    return [
        _Tile(symbol, label, shown) for symbol, label, raw, read in fields if (shown := read(raw))
    ]


def _supplied_tiles(data: Mapping[str, object], ctx: RenderContext) -> list[_Tile]:
    """Every supplied reading of the grid, in the order a person reads a sky:
    rain and storm, wind, temperatures, the air, the sun, then the night."""
    lang = ctx.language

    def clock(value: object) -> str:
        text = scalar_text(value)
        return format_time(text, lang, ctx.timezone) if text else ""

    weather: list[_Field] = [
        (
            Icons.RAINY,
            V3Messages.get_precipitation(lang),
            first_present(data, "precipitation_probability", "pop"),
            _percent,
        ),
        (
            Icons.STORMY,
            card_label("weather_thunder", lang),
            data.get("thunderstorm_probability"),
            _percent,
        ),
        (Icons.RAINY, card_label("weather_rain", lang), data.get("rain_amount"), scalar_text),
        (Icons.SNOWY, card_label("weather_snow", lang), data.get("snow_amount"), scalar_text),
        (Icons.WIND, card_label("weather_gust", lang), data.get("wind_gust"), scalar_text),
        (Icons.HUMIDITY, card_label("dew_point", lang), data.get("dew_point"), scalar_text),
        (Icons.TEMPERATURE, card_label("heat_index", lang), data.get("heat_index"), scalar_text),
        (Icons.TEMPERATURE, card_label("wind_chill", lang), data.get("wind_chill"), scalar_text),
        (
            Icons.TEMPERATURE,
            card_label("weather_change_24h", lang),
            data.get("temp_change_24h"),
            scalar_text,
        ),
    ]
    air_and_sun: list[_Field] = [
        (Icons.PRESSURE, V3Messages.get_pressure(lang), data.get("pressure"), scalar_text),
        (Icons.VISIBILITY, V3Messages.get_visibility(lang), data.get("visibility"), scalar_text),
        (
            Icons.CLOUD_COVER,
            V3Messages.get_cloud_cover(lang),
            first_present(data, "clouds", "cloud_cover"),
            _percent,
        ),
        (Icons.SUNRISE, card_label("weather_sunrise", lang), data.get("sunrise"), clock),
        (Icons.SUNSET, card_label("weather_sunset", lang), data.get("sunset"), clock),
    ]
    uv = scalar_text(first_present(data, "uv_index", "uv"))
    band = uv_band(uv, lang) if uv else ""
    ultraviolet = [_Tile(Icons.SUNNY, V3Messages.get_uv_index(lang), uv, band)] if band else []
    night = scalar_text(data.get("night_description"))
    after_dark = (
        [_Tile(Icons.CLEAR_NIGHT, card_label("weather_night", lang), night, wide=True)]
        if night
        else []
    )
    return _tiles(weather) + ultraviolet + _tiles(air_and_sun) + after_dark


def _tile_html(tile: _Tile) -> str:
    # A real space before the band: the text read is « 3 Modéré », never « 3Modéré ».
    band = (
        f' <span class="lia-weather-detail__band">{escape_html(tile.band)}</span>'
        if tile.band
        else ""
    )
    wide = " lia-weather-detail--wide" if tile.wide else ""
    return (
        f'<div class="lia-weather-detail{wide}">'
        f'<dt class="lia-weather-detail__label">{icon(tile.symbol)}<span class="lia-weather-detail__name">{escape_html(tile.label)}</span></dt>'
        f'<dd class="lia-weather-detail__value">{escape_html(tile.value)}{band}</dd>'
        "</div>"
    )


def weather_detail_grid(
    data: Mapping[str, object], ctx: RenderContext, *, temperature_span: str = ""
) -> str:
    """The supplied supplementary readings as a grid of tiles.

    Args:
        data: The weather reading (a current reading, a day or an hour).
        ctx: The render context (language and display timezone).
        temperature_span: The day's range, already formatted, for a reading that
            does not state it elsewhere; empty for one that does.

    Returns:
        The grid, then the instant the provider observed the reading, or ``""``
        when nothing was supplied.
    """
    tiles = _supplied_tiles(data, ctx)
    if temperature_span:
        tiles.insert(
            0, _Tile(Icons.TEMPERATURE, V3Messages.get_temp_range(ctx.language), temperature_span)
        )
    grid = (
        f'<dl class="lia-weather-details">{"".join(_tile_html(tile) for tile in tiles)}</dl>'
        if tiles
        else ""
    )
    observed = ""
    if (instant := parse_rfc3339(data.get("observation_time"))) is not None:
        stamp = format_full_date(instant, ctx.language, ctx.timezone, include_time=True)
        observed = (
            f'<p class="lia-weather-details__observed">{icon(Icons.SCHEDULE)}'
            f"<span>{escape_html(stamp)}</span></p>"
        )
    return grid + observed
