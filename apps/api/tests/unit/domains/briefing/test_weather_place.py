"""The weather's place: the one door every weather reader opens (``_open_weather``).

The weather page tells a person without a place « share your position or give your
home address »; the door used to read the PROACTIVE cascade, which requires a home,
so a person sharing a fresh position and no home got nothing on the page, the card,
the agenda or a weather routine. The door now reads the person-facing place
(:meth:`UserLocationService.get_effective_location`), the weather alerts' rules.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.briefing import weather_fetchers
from src.domains.briefing.exceptions import LocationNotConfiguredError
from src.domains.briefing.weather_page_schemas import LivePosition
from src.domains.users.models import User
from src.domains.users.user_location_service import NoLocationAvailableError

pytestmark = pytest.mark.unit

_FETCHERS = "src.domains.briefing.weather_fetchers"


@asynccontextmanager
async def _db() -> AsyncIterator[object]:
    yield MagicMock()


def _locator(**place: object) -> MagicMock:
    locator = MagicMock()
    locator.get_effective_location = AsyncMock(**place)
    locator.get_effective_location_for_proactive = AsyncMock(
        side_effect=AssertionError("the weather reads the person's place, not the proactive one")
    )
    return locator


async def _open(
    locator: MagicMock, client: MagicMock, live: LivePosition | None = None
) -> tuple[object, object, bool]:
    with (
        patch(f"{_FETCHERS}.get_db_context", _db),
        patch(f"{_FETCHERS}.open_weather_client", AsyncMock(return_value=client)),
        patch(f"{_FETCHERS}.UserLocationService", MagicMock(return_value=locator)),
    ):
        return await weather_fetchers._open_weather(
            User(id=uuid4()), with_environment=False, live=live
        )


async def test_the_weather_is_read_where_the_person_is() -> None:
    position = SimpleNamespace(lat=48.85, lon=2.35, source="last_known")
    client = MagicMock(close=AsyncMock())

    opened, location, environment = await _open(_locator(return_value=position), client)

    assert opened is client and location is position and environment is False
    client.close.assert_not_awaited()


async def test_no_place_is_said_and_the_client_is_closed() -> None:
    client = MagicMock(close=AsyncMock())

    with pytest.raises(LocationNotConfiguredError):
        await _open(_locator(side_effect=NoLocationAvailableError()), client)

    client.close.assert_awaited_once()


async def test_where_the_browser_is_wins_over_the_stored_places() -> None:
    # The weather page's read, the browser's geolocation on (owner, 2026-12-14): the position is
    # read where the person is, the stored places never read, nothing kept.
    locator = _locator(return_value=SimpleNamespace(lat=1.0, lon=1.0, source="home"))
    client = MagicMock(close=AsyncMock())

    _, location, _ = await _open(locator, client, LivePosition(lat=45.9, lon=6.13))

    assert (location.lat, location.lon, location.source) == (45.9, 6.13, "live")
    locator.get_effective_location.assert_not_awaited()
    assert weather_fetchers._place_source(location) == "live"
