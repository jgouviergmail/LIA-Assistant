"""The window of LIA's weather alerts the feed reads, on real PostgreSQL (ADR-422)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from src.domains.weather_alerts.models import FiringKind, WeatherAlertFiring
from src.domains.weather_alerts.repository import WeatherAlertFiringRepository
from src.domains.weather_alerts.vocabulary import AlertPlace
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.feed.conftest import SessionFactory

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 14, 9, tzinfo=UTC)


async def test_the_window_holds_the_persons_own_firings_newest_first(
    sessions: SessionFactory, async_engine: Any, committed_user_ids: list[UUID]
) -> None:
    me = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)

    def firing(owner: UUID, key: str, hours_ago: int) -> WeatherAlertFiring:
        return WeatherAlertFiring(
            user_id=owner,
            kind=FiringKind.RULE,
            dedup_key=key,
            place=AlertPlace.HOME,
            severity="moderate",
            title=f"Alert {key}",
            event_at=NOW,
            claimed_at=NOW - timedelta(hours=hours_ago),
        )

    async with sessions() as db:
        db.add_all(
            [
                firing(me, "older", 5),
                firing(me, "newer", 1),
                firing(me, "outside", 24 * 20),
                firing(stranger, "theirs", 1),
            ]
        )

    async with sessions() as db:
        rows, total = await WeatherAlertFiringRepository(db).fired_since(
            me, NOW - timedelta(days=14), limit=1
        )

    assert [row.dedup_key for row in rows] == ["newer"]
    assert total == 2
