"""The authorities' alerts in the weather answers: read through one door, stated honestly.

A weather answer carries the official alerts of the period it covers, read
beside the forecast. What it carries says what kind of nothing an empty list is
(ADR-292): ``empty`` (the provider covers the point, nothing concerns the
period), ``not_covered`` (no alert service there) or ``unavailable`` (could not
look) — never « no alert » for « could not look ».
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest

from src.core.constants import WEATHER_ALERT_TEXT_MAX_CHARS
from src.core.exceptions import ConnectorAPIError
from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.tools.weather_official_alerts import official_alerts_view
from src.domains.agents.tools.weather_schemas import WeatherForecastItem
from src.domains.agents.tools.weather_tools import (
    _get_current_weather_tool_impl,
    _get_hourly_forecast_tool_impl,
    _get_weather_forecast_tool_impl,
)
from src.domains.connectors.clients.google_weather_alerts import (
    PublicAlert,
    PublicAlertSeverity,
    not_covered,
)
from src.domains.connectors.official_alerts import (
    OfficialAlertsReading,
    OfficialAlertsState,
    read_official_alerts,
)

pytestmark = pytest.mark.unit

MODULE = "src.domains.agents.tools.weather_tools"
_NOW = int(datetime.now(UTC).timestamp())


def _alert(**overrides: Any) -> PublicAlert:
    alert: PublicAlert = {
        "id": "2.49.0.0.250.0.FR.20261120060046.958021",
        "title": "Vigilance orange vent",
        "event_type": "WIND",
        "severity": PublicAlertSeverity.SEVERE,
        "certainty": "LIKELY",
        "urgency": "FUTURE",
        "area": "Calvados; Paris; Hauts-de-Seine; Seine-Saint-Denis; Val-de-Marne",
        "description": "Des rafales de 100 à 110 km/h sont attendues.",
        "instructions": ["Limitez vos déplacements."],
        "start": _NOW - 3600,
        "end": _NOW + 6 * 3600,
        "utc_offset_seconds": 3600,
        "publisher": "METEO_ALARM_FR",
        "source_name": "Météo-France",
        "source_url": "http://www.meteofrance.com/accueil",
    }
    return {**alert, **overrides}  # type: ignore[typeddict-item]


def _used(*alerts: PublicAlert, truncated: bool = False) -> OfficialAlertsReading:
    return {"state": OfficialAlertsState.USED, "alerts": list(alerts), "truncated": truncated}


class TestTheReader:
    async def test_alerts_in_force_are_used(self) -> None:
        client = AsyncMock()
        client.get_public_alerts = AsyncMock(
            return_value={"covered": True, "region": "FR", "alerts": [_alert()], "truncated": True}
        )

        reading = await read_official_alerts(client, 48.85, 2.35, "fr")

        assert reading["state"] is OfficialAlertsState.USED
        assert reading["truncated"] is True
        client.get_public_alerts.assert_awaited_once_with(48.85, 2.35, lang="fr")

    async def test_a_covered_point_with_none_is_empty(self) -> None:
        client = AsyncMock()
        client.get_public_alerts = AsyncMock(
            return_value={"covered": True, "region": "US", "alerts": [], "truncated": False}
        )

        assert (await read_official_alerts(client, 1, 2, "en"))[
            "state"
        ] is OfficialAlertsState.EMPTY

    async def test_a_point_without_an_alert_service_is_not_covered(self) -> None:
        client = AsyncMock()
        client.get_public_alerts = AsyncMock(return_value=not_covered())

        reading = await read_official_alerts(client, 0, -140, "en")

        assert reading["state"] is OfficialAlertsState.NOT_COVERED

    @pytest.mark.parametrize(
        "failure",
        [
            ConnectorAPIError(connector_type="google_weather", status_code=503, detail="down"),
            httpx.ConnectTimeout("slow"),
            TimeoutError(),
        ],
    )
    async def test_a_provider_failure_is_unavailable_never_none(self, failure: Exception) -> None:
        client = AsyncMock()
        client.get_public_alerts = AsyncMock(side_effect=failure)

        reading = await read_official_alerts(client, 1, 2, "fr")

        assert reading == {
            "state": OfficialAlertsState.UNAVAILABLE,
            "alerts": [],
            "truncated": False,
        }


class TestTheView:
    def test_an_alert_is_stated_on_the_person_s_clock_without_its_area(self) -> None:
        alert = _alert(start=1_763_614_800, end=1_763_679_600)  # 05:00Z and 23:00Z, 2025-11-20

        view = official_alerts_view(_used(alert), "Europe/Paris", (1_763_614_800, 1_763_679_600))

        assert view == {
            "status": "used",
            "alerts": [
                {
                    "title": "Vigilance orange vent",
                    "severity": "SEVERE",
                    "event": "WIND",
                    "starts": "2025-11-20T06:00+01:00",
                    "ends": "2025-11-21T00:00+01:00",
                    "source": "Météo-France",
                    "source_url": "http://www.meteofrance.com/accueil",
                    "description": "Des rafales de 100 à 110 km/h sont attendues.",
                    "instructions": ["Limitez vos déplacements."],
                }
            ],
        }

    def test_an_alert_outside_the_period_is_not_stated(self) -> None:
        later = _alert(start=_NOW + 3 * 86400, end=_NOW + 4 * 86400)

        view = official_alerts_view(_used(later), "UTC", (_NOW, _NOW + 86400))

        assert view == {"status": "empty", "alerts": []}

    def test_an_alert_with_no_end_stays_stated(self) -> None:
        view = official_alerts_view(
            _used(_alert(end=None)), "UTC", (_NOW + 86400, _NOW + 2 * 86400)
        )

        assert [alert["title"] for alert in view["alerts"]] == ["Vigilance orange vent"]
        assert "ends" not in view["alerts"][0]

    def test_a_long_text_is_cut_and_the_cut_stated(self) -> None:
        long = "x" * (WEATHER_ALERT_TEXT_MAX_CHARS + 50)

        [view] = official_alerts_view(_used(_alert(description=long)), "UTC", (_NOW, _NOW + 3600))[
            "alerts"
        ]

        assert len(view["description"]) == WEATHER_ALERT_TEXT_MAX_CHARS + 1  # "…"
        assert view["cut"] is True

    def test_a_page_cut_is_stated(self) -> None:
        view = official_alerts_view(_used(_alert(), truncated=True), "UTC", (_NOW, _NOW + 3600))

        assert view["truncated"] is True

    @pytest.mark.parametrize(
        "state", [OfficialAlertsState.NOT_COVERED, OfficialAlertsState.UNAVAILABLE]
    )
    def test_what_kind_of_nothing_is_kept(self, state: OfficialAlertsState) -> None:
        reading: OfficialAlertsReading = {"state": state, "alerts": [], "truncated": False}

        assert official_alerts_view(reading, "UTC", (_NOW, _NOW + 1))["status"] == state.value


CURRENT: dict[str, Any] = {
    "dt": _NOW,
    "main": {"temp": 6.0, "humidity": 70},
    "weather": [{"main": "Clouds", "description": "nuageux", "icon": "04d"}],
    "wind": {"speed": 5.0, "gust": 15.0},
    "sys": {"country": "FR"},
    "name": "Paris",
}


def _client() -> AsyncMock:
    client = AsyncMock()
    client.get_current_weather = AsyncMock(return_value=CURRENT)
    client.get_daily_summaries = AsyncMock(return_value=[])
    client.get_public_alerts = AsyncMock(
        return_value={"covered": True, "region": "FR", "alerts": [_alert()], "truncated": False}
    )
    return client


async def _execute(tool: Any, client: AsyncMock, **kwargs: Any) -> dict[str, Any]:
    with (
        patch(
            "src.domains.agents.tools.weather_location.forward_geocode",
            AsyncMock(return_value=(48.85, 2.35, "Paris", "FR")),
        ),
        patch(f"{MODULE}.person_timezone_and_language", AsyncMock(return_value=("UTC", "fr"))),
        patch(f"{MODULE}.attach_environment_extras", AsyncMock(return_value=None)),
        patch(f"{MODULE}.publish_companion_weather", AsyncMock(return_value=True)),
    ):
        return await tool.execute_api_call(
            client, uuid4(), location="Paris", units="metric", **kwargs
        )


class TestTheAnswers:
    async def test_the_current_answer_carries_the_alerts_into_its_registry_item(self) -> None:
        result = await _execute(_get_current_weather_tool_impl, _client())

        alerts = result["data"]["official_alerts"]
        assert alerts["status"] == "used"
        assert [alert["title"] for alert in alerts["alerts"]] == ["Vigilance orange vent"]
        output = _get_current_weather_tool_impl.format_registry_response(result)
        [item] = output.registry_updates.values()
        restored = RegistryItem.model_validate_json(item.model_dump_json())
        assert restored.payload["official_alerts"] == alerts
        context = WeatherForecastItem.model_validate(restored.payload)
        assert WeatherForecastItem.model_validate_json(context.model_dump_json()) == context

    async def test_alerts_that_could_not_be_read_never_cost_the_answer(self) -> None:
        client = _client()
        client.get_public_alerts = AsyncMock(
            side_effect=ConnectorAPIError(
                connector_type="google_weather", status_code=500, detail="down"
            )
        )

        result = await _execute(_get_current_weather_tool_impl, client)

        assert result["success"] is True
        assert result["data"]["official_alerts"] == {"status": "unavailable", "alerts": []}

    async def test_a_failed_current_read_raises_once_every_sibling_settled(self) -> None:
        client = _client()
        refusal = ConnectorAPIError(connector_type="google_weather", status_code=403, detail="no")
        client.get_current_weather = AsyncMock(side_effect=refusal)

        with pytest.raises(ConnectorAPIError):
            await _execute(_get_current_weather_tool_impl, client)

        client.get_daily_summaries.assert_awaited_once()
        client.get_public_alerts.assert_awaited_once()

    async def test_the_forecast_states_the_alerts_on_its_first_day_only(self) -> None:
        today = datetime.now(UTC).date()
        client = _client()
        client.get_daily_summaries = AsyncMock(
            return_value=[
                {
                    "date": (today + timedelta(days=offset)).isoformat(),
                    "temp_min": 4.0,
                    "temp_max": 9.0,
                    "day": {"main": "Rain", "description": "pluie", "icon": "10d"},
                }
                for offset in range(3)
            ]
        )

        result = await _execute(_get_weather_forecast_tool_impl, client, days=3)
        output = _get_weather_forecast_tool_impl.format_registry_response(result)

        payloads = [item.payload for item in output.registry_updates.values()]
        assert "official_alerts" in payloads[0]
        assert all("official_alerts" not in payload for payload in payloads[1:])
        assert output.structured_data["official_alerts"]["status"] == "used"

    async def test_the_hourly_answer_states_the_alerts_of_its_hours(self) -> None:
        hours = [
            {
                "dt": _NOW + 3600 * hour,
                "main": {"temp": 5.0},
                "weather": [{"main": "Rain", "description": "pluie", "icon": "10d"}],
                "wind": {},
            }
            for hour in range(3)
        ]
        client = _client()
        client.get_hourly_forecast = AsyncMock(return_value={"list": hours, "city": {}})

        result = await _execute(_get_hourly_forecast_tool_impl, client, hours=3)

        assert result["data"]["interval"] == "1 hour"
        assert result["data"]["official_alerts"]["status"] == "used"
        output = _get_hourly_forecast_tool_impl.format_registry_response(result)
        [item] = output.registry_updates.values()
        assert item.payload["official_alerts"]["alerts"][0]["severity"] == "SEVERE"
        assert item.payload["interval_hours"] == 1
