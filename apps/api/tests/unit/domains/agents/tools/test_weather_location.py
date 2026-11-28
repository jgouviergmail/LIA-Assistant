"""A coordinate-only weather request retains its resolved place through the card."""

from unittest.mock import AsyncMock, patch

import pytest

from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.weather_card import WeatherCard
from src.domains.agents.tools.location_resolution import ResolvedLocation
from src.domains.agents.tools.weather_formatting import _format_current_weather_response
from src.domains.agents.tools.weather_location import WeatherPoint, weather_point
from src.domains.agents.tools.weather_registry import current_output

pytestmark = pytest.mark.unit

_MODULE = "src.domains.agents.tools.weather_location"
_RESOLVER = "src.domains.agents.tools.location_resolution.resolve_location"


@pytest.mark.parametrize("source", ["browser", "last_known"])
async def test_coordinate_only_place_reaches_the_weather_card(source: str) -> None:
    """Google Weather supplies no place name for a latitude/longitude request."""
    resolved = ResolvedLocation(lat=45.75, lon=4.85, source=source)
    with (
        patch(_RESOLVER, AsyncMock(return_value=(resolved, None))),
        patch(f"{_MODULE}.resolve_city_name", AsyncMock(return_value="Lyon")) as city,
    ):
        point = await weather_point("auto", None, "", "fr", "weather_location_auto_resolved")

    assert isinstance(point, WeatherPoint)
    assert point == WeatherPoint(45.75, 4.85, "Lyon", "", own=True)
    city.assert_awaited_once_with(lat=45.75, lon=4.85)
    result = _format_current_weather_response(
        {"name": "", "main": {"temp": 11}, "sys": {"country": ""}},
        point.name,
        point.country,
        point.lat,
        point.lon,
        "metric",
    )
    output = current_output(result, "fr")
    item = next(iter(output.registry_updates.values()))
    html = WeatherCard().render(item.payload, RenderContext(language="fr"))
    assert '<div class="lia-weather__city">Lyon</div>' in html
    assert "11°C" in html


async def test_known_address_does_not_request_another_name() -> None:
    resolved = ResolvedLocation(45.75, 4.85, "home", "Existing address")
    with (
        patch(_RESOLVER, AsyncMock(return_value=(resolved, None))),
        patch(f"{_MODULE}.resolve_city_name", AsyncMock()) as city,
    ):
        point = await weather_point(None, None, "", "en", "weather_location_auto_resolved")

    assert point == WeatherPoint(45.75, 4.85, "Existing address", "", own=True)
    city.assert_not_awaited()


async def test_unavailable_city_preserves_coordinates_without_inventing_a_name() -> None:
    resolved = ResolvedLocation(45.75, 4.85, "browser")
    with (
        patch(_RESOLVER, AsyncMock(return_value=(resolved, None))),
        patch(f"{_MODULE}.resolve_city_name", AsyncMock(return_value=None)),
    ):
        point = await weather_point(None, None, "", "en", "weather_location_auto_resolved")

    assert point == WeatherPoint(45.75, 4.85, "", "", own=True)


async def test_named_city_keeps_its_forward_geocoded_identity() -> None:
    with (
        patch(f"{_MODULE}.forward_geocode", AsyncMock(return_value=(45.75, 4.85, "Lyon", "FR"))),
        patch(f"{_MODULE}.resolve_city_name", AsyncMock()) as city,
    ):
        point = await weather_point("Lyon", None, "", "fr", "weather_location_auto_resolved")

    assert point == WeatherPoint(45.75, 4.85, "Lyon", "FR", own=False)
    city.assert_not_awaited()
