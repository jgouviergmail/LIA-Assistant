"""The dashboard's weather card states the provider's own figures and the authorities' alerts.

2026-11-20 measurements: the card's low and high were read from hourly slots
that carry no low or high (always empty with Google); its strip and the chat's
daily forecast disagreed by up to 2.0 °C. The card now reads the provider's
summary of the PLACE's today, the next hours one by one, and the official
alerts of its 24 hours, saying what kind of nothing an empty list is.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from src.domains.briefing.daily_strip import daily_items_from_summaries
from src.domains.briefing.schemas import WeatherData
from src.domains.briefing.weather_section import format_weather_data
from src.domains.connectors.clients.google_weather_alerts import PublicAlert, PublicAlertSeverity
from src.domains.connectors.official_alerts import OfficialAlertsReading, OfficialAlertsState

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


def _today(zone: ZoneInfo = PARIS) -> str:
    return datetime.now(zone).date().isoformat()


def _summary(date_iso: str, **halves: Any) -> dict[str, Any]:
    return {
        "date": date_iso,
        "temp_min": 4.4,
        "temp_max": 12.6,
        "conditions": ["Clouds", "Rain"],
        "sunrise": int(datetime(2026, 11, 20, 7, 7, tzinfo=UTC).timestamp()),
        "sunset": int(datetime(2026, 11, 20, 16, 4, tzinfo=UTC).timestamp()),
        **halves,
    }


def _hours(count: int) -> dict[str, Any]:
    return {
        "list": [
            {
                "dt": int((NOW + timedelta(hours=hour)).timestamp()),
                "main": {"temp": 10.0 - hour * 0.25},
                "weather": [{"main": "Rain" if hour == 5 else "Clouds"}],
                "pop": 0.6 if hour == 5 else 0.1,
            }
            for hour in range(count)
        ]
    }


def _alert(**overrides: Any) -> PublicAlert:
    alert: PublicAlert = {
        "id": "x",
        "title": "Vigilance orange vent",
        "event_type": "WIND",
        "severity": PublicAlertSeverity.SEVERE,
        "certainty": "LIKELY",
        "urgency": "FUTURE",
        "area": "Paris",
        "description": "Rafales.",
        "instructions": [],
        "start": int((NOW - timedelta(hours=2)).timestamp()),
        "end": int((NOW + timedelta(hours=8)).timestamp()),
        "utc_offset_seconds": 3600,
        "publisher": "METEO_ALARM_FR",
        "source_name": "Météo-France",
        "source_url": "http://www.meteofrance.com/accueil",
    }
    return {**alert, **overrides}  # type: ignore[typeddict-item]


def _card(
    *,
    summaries: list[dict[str, Any]] | None = None,
    alerts: OfficialAlertsReading | None = None,
    current: dict[str, Any] | None = None,
) -> WeatherData:
    return format_weather_data(
        current=current
        or {"main": {"temp": 9.9, "feels_like": 7.2}, "weather": [{"main": "Clouds"}], "wind": {}},
        forecast=_hours(24),
        city="Paris",
        user_tz=PARIS,
        daily_forecast_days=5,
        now=NOW,
        daily_summaries=[_summary(_today())] if summaries is None else summaries,
        official_alerts=alerts,
    )


class TestTodayIsTheProvidersDay:
    def test_additional_measurements_are_received_values(self) -> None:
        card = _card(current={"main": {"temp": 9.9, "humidity": 82, "pressure": 1017}, "uvi": 2.4})

        assert card.humidity_percent == 82
        assert card.pressure_hpa == 1017
        assert card.uv_index == 2.4

    def test_missing_additional_measurements_stay_absent(self) -> None:
        card = _card()

        assert card.humidity_percent is None
        assert card.pressure_hpa is None
        assert card.uv_index is None

    def test_the_range_and_the_sun_are_today_s_summary(self) -> None:
        card = _card()

        assert (card.temperature_min_c, card.temperature_max_c) == (4.4, 12.6)
        assert (card.sunrise_local, card.sunset_local) == ("08:07", "17:04")
        assert card.feels_like_c == 7.2

    def test_without_today_s_summary_the_range_is_absent_not_guessed(self) -> None:
        yesterday = (datetime.now(PARIS) - timedelta(days=1)).date().isoformat()

        card = _card(summaries=[_summary(yesterday)])

        assert card.temperature_min_c is None and card.temperature_max_c is None
        assert card.sunrise_local is None

    def test_today_is_the_place_s_date(self) -> None:
        tokyo = ZoneInfo("Asia/Tokyo")
        current = {"main": {"temp": 9.0}, "weather": [], "wind": {}, "timezone": "Asia/Tokyo"}

        card = _card(summaries=[_summary(_today(tokyo))], current=current)

        assert card.temperature_max_c == 12.6


class TestTheNextHours:
    def test_one_point_per_hour_on_the_person_s_clock(self) -> None:
        card = _card()

        assert len(card.hourly_forecast) == 24
        first = card.hourly_forecast[0]
        assert first.time_local == NOW.astimezone(PARIS).strftime("%H:%M")
        assert first.temperature_c == 10.0
        assert first.precipitation_percent == 10
        assert card.hourly_forecast[5].condition_code == "Rain"

    def test_the_next_three_hours_chance_is_their_highest(self) -> None:
        card = _card()

        assert card.precipitation_probability == 0.1

    def test_the_change_to_come_is_read_hour_by_hour(self) -> None:
        card = _card()

        assert card.forecast_alert is not None
        assert card.forecast_alert.kind.value == "rain"
        assert card.forecast_alert.time == (NOW + timedelta(hours=5)).astimezone(PARIS).strftime(
            "%H:%M"
        )


class TestTheOfficialAlerts:
    def test_an_alert_in_force_is_stated_with_its_authority(self) -> None:
        reading: OfficialAlertsReading = {
            "state": OfficialAlertsState.USED,
            "alerts": [_alert()],
            "truncated": False,
        }

        card = _card(alerts=reading)

        assert card.official_alerts is not None
        assert card.official_alerts.state is OfficialAlertsState.USED
        [alert] = card.official_alerts.alerts
        assert (alert.title, alert.severity, alert.source_name) == (
            "Vigilance orange vent",
            PublicAlertSeverity.SEVERE,
            "Météo-France",
        )
        assert alert.ends_at == NOW + timedelta(hours=8)
        ends = (NOW + timedelta(hours=8)).astimezone(PARIS)
        assert (alert.ends_local, alert.ends_date_iso) == (
            ends.strftime("%H:%M"),
            ends.date().isoformat(),
        )
        assert alert.in_force is True
        assert card.today_iso == NOW.astimezone(PARIS).date().isoformat()

    def test_an_announced_alert_is_not_in_force(self) -> None:
        soon = _alert(start=int((NOW + timedelta(hours=3)).timestamp()), end=None)
        reading: OfficialAlertsReading = {
            "state": OfficialAlertsState.USED,
            "alerts": [soon],
            "truncated": False,
        }

        card = _card(alerts=reading)

        assert card.official_alerts is not None
        [alert] = card.official_alerts.alerts
        assert alert.in_force is False
        assert alert.ends_local is None and alert.ends_date_iso is None
        assert alert.starts_local == (NOW + timedelta(hours=3)).astimezone(PARIS).strftime("%H:%M")

    def test_an_alert_beyond_the_card_s_day_is_not_stated(self) -> None:
        later = _alert(
            start=int((NOW + timedelta(days=2)).timestamp()),
            end=int((NOW + timedelta(days=3)).timestamp()),
        )
        reading: OfficialAlertsReading = {
            "state": OfficialAlertsState.USED,
            "alerts": [later],
            "truncated": False,
        }

        card = _card(alerts=reading)

        assert card.official_alerts is not None
        assert card.official_alerts.state is OfficialAlertsState.EMPTY
        assert card.official_alerts.alerts == []

    @pytest.mark.parametrize(
        "state", [OfficialAlertsState.NOT_COVERED, OfficialAlertsState.UNAVAILABLE]
    )
    def test_what_kind_of_nothing_is_kept(self, state: OfficialAlertsState) -> None:
        card = _card(alerts={"state": state, "alerts": [], "truncated": False})

        assert card.official_alerts is not None and card.official_alerts.state is state

    def test_the_payload_survives_its_cache_round_trip(self) -> None:
        reading: OfficialAlertsReading = {
            "state": OfficialAlertsState.USED,
            "alerts": [_alert(end=None)],
            "truncated": True,
        }
        card = _card(alerts=reading)

        restored = WeatherData.model_validate_json(card.model_dump_json())

        assert restored == card
        assert restored.official_alerts is not None and restored.official_alerts.truncated

    def test_a_card_cached_before_these_fields_still_reads(self) -> None:
        legacy = _card().model_dump(mode="json")
        for key in (
            "feels_like_c",
            "sunrise_local",
            "sunset_local",
            "hourly_forecast",
            "official_alerts",
            "today_iso",
        ):
            legacy.pop(key)

        restored = WeatherData.model_validate(legacy)

        assert restored.official_alerts is None and restored.hourly_forecast == []


class TestTheStrip:
    def test_each_day_states_its_highest_chances(self) -> None:
        summary = _summary(
            "2026-11-21",
            day={"main": "Rain", "pop": 0.7, "thunder_pop": 0.1},
            night={"main": "Clouds", "pop": 0.2, "thunder_pop": 0.0},
        )

        [day] = daily_items_from_summaries([summary], 5)

        assert (day.precipitation_percent, day.thunderstorm_percent) == (70, 10)

    def test_a_day_without_chances_states_none(self) -> None:
        [day] = daily_items_from_summaries([_summary("2026-11-21")], 5)

        assert day.precipitation_percent is None and day.thunderstorm_percent is None
