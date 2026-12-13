"""The world's scenery follows the same sun as the companion (ADR-294, follow-up of 2026-12-11).

The 3D world and the chat's face read one phase of the day (`dayPhaseAt` on the page):
their environment answers carry the same days of sun, through the one door
(``read_companion_sun``) — never a provider call of their own.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.connectors.companion_sun import CompanionSunDay
from src.domains.users.models import User
from src.domains.world.environment import read_environment

pytestmark = pytest.mark.unit

MODULE = "src.domains.world.environment"
SUN = CompanionSunDay(
    sunrise=datetime(2026, 12, 11, 7, 39, tzinfo=UTC),
    sunset=datetime(2026, 12, 11, 15, 53, tzinfo=UTC),
)


@asynccontextmanager
async def _db() -> AsyncIterator[MagicMock]:
    yield MagicMock()


async def test_the_world_carries_the_sun_kept_at_the_persons_place() -> None:
    owner = User(id=uuid4(), language="fr", timezone="Europe/Paris")
    with (
        patch(f"{MODULE}.get_db_context", _db),
        patch(f"{MODULE}.require_capability_fresh", AsyncMock()),
        patch(
            "src.domains.briefing.service.BriefingService.read_cached_weather",
            AsyncMock(return_value=None),
        ),
        patch(f"{MODULE}.read_companion_sun", AsyncMock(return_value=[SUN])) as sun,
    ):
        environment = await read_environment(owner)

    assert environment.sun == [SUN]
    assert environment.weather is None
    assert sun.await_args.args[0] == owner.id
