"""Weather functional category + platform-key connector types.

The "weather" category holds the instance's Google Weather alone (keyless,
ADR-307; OpenWeatherMap retired 2026-11-20). Platform-key types are
self-describing (``ConnectorType.uses_global_api_key``) — the ConnectorTool
base picks the credentials path from the RESOLVED type.
"""

from __future__ import annotations

import pytest

from src.domains.connectors.models import (
    CONNECTOR_FUNCTIONAL_CATEGORIES,
    ConnectorType,
)

pytestmark = pytest.mark.unit


class TestWeatherCategory:
    def test_google_weather_and_environment_types_exist(self) -> None:
        assert ConnectorType.GOOGLE_WEATHER.value == "google_weather"
        assert ConnectorType.GOOGLE_ENVIRONMENT.value == "google_environment"

    def test_weather_category_is_google_weather_alone(self) -> None:
        assert CONNECTOR_FUNCTIONAL_CATEGORIES["weather"] == frozenset(
            {ConnectorType.GOOGLE_WEATHER}
        )

    def test_openweathermap_is_retired(self) -> None:
        assert "openweathermap" not in {member.value for member in ConnectorType}

    def test_environment_is_not_in_the_weather_category(self) -> None:
        """AQ/pollen are platform services the administrator switches on their own."""
        assert ConnectorType.GOOGLE_ENVIRONMENT not in CONNECTOR_FUNCTIONAL_CATEGORIES["weather"]


class TestUsesGlobalApiKeyProperty:
    @pytest.mark.parametrize(
        "connector_type",
        [
            ConnectorType.GOOGLE_PLACES,
            ConnectorType.GOOGLE_ROUTES,
            ConnectorType.GOOGLE_WEATHER,
            ConnectorType.GOOGLE_ENVIRONMENT,
        ],
    )
    def test_platform_key_types(self, connector_type: ConnectorType) -> None:
        assert connector_type.uses_global_api_key is True

    @pytest.mark.parametrize(
        "connector_type",
        [
            ConnectorType.BRAVE_SEARCH,
            ConnectorType.GOOGLE_GMAIL,
            ConnectorType.APPLE_CALENDAR,
            ConnectorType.PERPLEXITY,
        ],
    )
    def test_user_credential_types(self, connector_type: ConnectorType) -> None:
        assert connector_type.uses_global_api_key is False
