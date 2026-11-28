"""The one weather door: the instance's Google Weather, or nothing.

``open_weather_client`` is where the card, a weather routine, the heartbeat and
a proactive discussion obtain their client (OpenWeatherMap retired 2026-11-20).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.weather_provider import open_weather_client

pytestmark = pytest.mark.unit


class TestOpenWeatherClient:
    async def test_the_instance_serving_google_weather_yields_its_client(self) -> None:
        service = MagicMock()
        service.is_connector_active = AsyncMock(return_value=True)
        user_id = uuid4()

        client = await open_weather_client(user_id, service)

        assert isinstance(client, GoogleWeatherClient)
        assert client.user_id == user_id
        service.is_connector_active.assert_awaited_once_with(user_id, ConnectorType.GOOGLE_WEATHER)

    async def test_the_instance_withholding_google_weather_yields_none(self) -> None:
        # Switched off by the administrator, or no platform key (ADR-307).
        service = MagicMock()
        service.is_connector_active = AsyncMock(return_value=False)

        assert await open_weather_client(uuid4(), service) is None


class TestGoogleWeatherClientContractSurface:
    async def test_close_is_a_safe_noop(self) -> None:
        """Every reader calls client.close() in finally — it must exist on a fresh client."""
        await GoogleWeatherClient(uuid4()).close()
