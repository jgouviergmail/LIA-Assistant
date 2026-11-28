"""The one door to a weather client: the instance's Google Weather.

Google Weather is keyless (ADR-307): whether it serves an account is the
instance's answer — the administrator's switch and the platform
``GOOGLE_API_KEY`` — never a per-account row. Every reader (the briefing card,
a weather routine, the heartbeat, a proactive discussion) opens its client
here, so the switch and the key are read in one place.

OpenWeatherMap, a person's own key, was retired on 2026-11-20: Google Weather
is the one weather source.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from src.domains.connectors.models import ConnectorType

if TYPE_CHECKING:
    from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient
    from src.domains.connectors.service import ConnectorService


async def open_weather_client(
    user_id: UUID, connector_service: ConnectorService
) -> GoogleWeatherClient | None:
    """The instance's weather client for this account, or None when it withholds it.

    Args:
        user_id: The account the calls are billed to.
        connector_service: Answers whether the instance serves Google Weather
            (the administrator's switch and the platform key).

    Returns:
        A client the CALLER owns and closes, or ``None`` when Google Weather
        does not serve this instance — never a fallback on another provider.
    """
    if not await connector_service.is_connector_active(user_id, ConnectorType.GOOGLE_WEATHER):
        return None
    from src.domains.connectors.clients.google_weather_client import GoogleWeatherClient

    return GoogleWeatherClient(user_id)
