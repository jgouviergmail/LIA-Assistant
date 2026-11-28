"""A weather preview must preserve an official source's missing or partial coverage."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.domains.connectors.clients.google_weather_alerts import PublicAlerts
from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.connectors.official_alerts import OfficialAlertsReading, OfficialAlertsState
from src.domains.weather_alerts import place_weather
from src.domains.weather_alerts.evaluation import PersonAlerts, evaluate_person
from src.domains.weather_alerts.schemas import WeatherAlertPreferencesResponse
from src.domains.weather_alerts.vocabulary import AlertPlace, OfficialLevel
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.unit


def _person(level: OfficialLevel = OfficialLevel.SEVERE) -> PersonAlerts:
    user = UserFactory.create()
    user.id = uuid4()
    return PersonAlerts(
        user=user,
        preferences=WeatherAlertPreferencesResponse(
            enabled=True,
            official_level=level,
            notify_start_hour=7,
            notify_end_hour=22,
        ),
        rules=[],
        rule_names={},
        home=(48.85, 2.35),
        position=None,
    )


@pytest.mark.parametrize(
    ("state", "truncated", "expected"),
    [
        (OfficialAlertsState.EMPTY, False, "read"),
        (OfficialAlertsState.NOT_COVERED, False, "not_covered"),
        (OfficialAlertsState.UNAVAILABLE, False, "unavailable"),
        (OfficialAlertsState.USED, True, "incomplete"),
    ],
)
async def test_provider_coverage_reaches_the_persons_preview(
    monkeypatch: pytest.MonkeyPatch,
    state: OfficialAlertsState,
    truncated: bool,
    expected: str,
) -> None:
    reading: OfficialAlertsReading = {"state": state, "alerts": [], "truncated": truncated}
    official = AsyncMock(return_value=reading)
    monkeypatch.setattr(place_weather, "read_official_alerts", official)
    person = _person()
    client = GoogleWeatherClient(person.user.id)
    try:
        result = await evaluate_person(person, client, now=datetime.now(UTC))
    finally:
        await client.close()
    assert result.states[AlertPlace.HOME].value == expected
    assert result.asked and result.triggers == []
    official.assert_awaited_once()


async def test_a_place_nobody_watches_is_not_claimed_as_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    official = AsyncMock()
    monkeypatch.setattr(place_weather, "read_official_alerts", official)
    person = _person(OfficialLevel.OFF)
    client = GoogleWeatherClient(person.user.id)
    try:
        result = await evaluate_person(person, client, now=datetime.now(UTC))
    finally:
        await client.close()
    assert result.states[AlertPlace.HOME].value == "not_requested"
    assert not result.asked
    official.assert_not_awaited()


async def test_an_empty_first_page_does_not_hide_the_unread_official_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    person = _person()
    client = GoogleWeatherClient(person.user.id)
    answer: PublicAlerts = {"covered": True, "region": "FR", "alerts": [], "truncated": True}
    monkeypatch.setattr(client, "get_public_alerts", AsyncMock(return_value=answer))
    try:
        result = await evaluate_person(person, client, now=datetime.now(UTC))
    finally:
        await client.close()
    assert result.states[AlertPlace.HOME].value == "incomplete"


def test_an_unreadable_zone_uses_the_declared_display_default() -> None:
    person = _person()
    person.user.timezone = "unknown/zone"
    assert person.zone.key == DEFAULT_USER_DISPLAY_TIMEZONE
