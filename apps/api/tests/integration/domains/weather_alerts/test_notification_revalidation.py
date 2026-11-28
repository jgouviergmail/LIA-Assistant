"""A weather read cannot notify from consent withdrawn while the provider ran."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Literal
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.security.utils import encrypt_data
from src.domains.users.models import User
from src.domains.weather_alerts.evaluation import PersonAlerts, load_person_alerts
from src.domains.weather_alerts.evaluator import OfficialTrigger, RuleTrigger
from src.domains.weather_alerts.models import FiringStatus, WeatherAlertFiring
from src.domains.weather_alerts.schemas import (
    WeatherAlertPreferencesUpdate,
    WeatherAlertRuleCreate,
    WeatherAlertRuleUpdate,
)
from src.domains.weather_alerts.service import WeatherAlertService
from src.domains.weather_alerts.vocabulary import (
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    OfficialLevel,
)
from src.infrastructure.scheduler import weather_alerts_runs as runs
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 21, 12, tzinfo=UTC)
Change = Literal[
    "disabled", "inactive", "deleted", "home", "rule_off", "rule_deleted", "threshold", "hours"
]


@pytest.fixture
def delivery_boundaries(monkeypatch: pytest.MonkeyPatch, async_engine: AsyncEngine) -> AsyncMock:
    """Only the outbound transport is replaced; every authorization read is real SQL."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    delivered = AsyncMock(return_value=True)
    monkeypatch.setattr(runs, "get_db_context", session)
    monkeypatch.setattr(runs, "send_proactive_notification", delivered)
    monkeypatch.setattr(runs, "is_capability_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(runs, "_now", lambda: NOW)
    monkeypatch.setattr(settings, "weather_alerts_enabled", True)
    return delivered


async def _snapshot(db: AsyncSession, user: User) -> tuple[PersonAlerts, RuleTrigger]:
    user.timezone = "UTC"
    user.home_location_encrypted = encrypt_data('{"lat":48.85,"lon":2.35}')
    service = WeatherAlertService(db)
    rule = await service.create_rule(
        user.id,
        WeatherAlertRuleCreate(
            name="Frost",
            metric=AlertMetric.TEMPERATURE,
            operator=AlertOperator.AT_MOST,
            threshold=2,
            window=AlertWindow.NEXT_24H,
            place=AlertPlace.HOME,
            severity=AlertSeverity.WARNING,
        ),
    )
    await service.update_preferences(user.id, WeatherAlertPreferencesUpdate(enabled=True))
    person = await load_person_alerts(db, user)
    trigger = RuleTrigger(
        person.rules[0], AlertPlace.HOME, 0.5, NOW + timedelta(hours=2), f"rule:{rule.id}"
    )
    await db.commit()
    return person, trigger


async def _change(db: AsyncSession, person: PersonAlerts, change: Change) -> None:
    service = WeatherAlertService(db)
    owner = person.user.id
    identity = person.rules[0].id
    if change == "disabled":
        await service.update_preferences(owner, WeatherAlertPreferencesUpdate(enabled=False))
    elif change == "hours":
        await service.update_preferences(
            owner, WeatherAlertPreferencesUpdate(notify_start_hour=15, notify_end_hour=20)
        )
    elif change == "rule_off":
        await service.update_rule(owner, identity, WeatherAlertRuleUpdate(enabled=False))
    elif change == "rule_deleted":
        await service.delete_rule(owner, identity)
    elif change == "threshold":
        await service.update_rule(owner, identity, WeatherAlertRuleUpdate(threshold=-10))
    else:
        user = await db.get(User, owner)
        assert user is not None
        if change == "inactive":
            user.is_active = False
        elif change == "deleted":
            user.deleted_at = NOW
        else:
            user.home_location_encrypted = None
    await db.commit()


async def test_unchanged_consent_delivers_and_settles(
    async_session: AsyncSession,
    test_user: User,
    delivery_boundaries: AsyncMock,
) -> None:
    person, trigger = await _snapshot(async_session, test_user)
    assert await runs._notify(person, trigger, run_id="weather-review", now=NOW)
    delivery_boundaries.assert_awaited_once()
    row = await async_session.scalar(
        select(WeatherAlertFiring).where(WeatherAlertFiring.user_id == test_user.id)
    )
    assert row is not None and row.status is FiringStatus.DELIVERED


@pytest.mark.parametrize(
    "change",
    ["disabled", "inactive", "deleted", "home", "rule_off", "rule_deleted", "threshold", "hours"],
)
async def test_withdrawal_during_a_read_prevents_both_claim_and_delivery(
    async_session: AsyncSession,
    async_engine: AsyncEngine,
    test_user: User,
    delivery_boundaries: AsyncMock,
    change: Change,
) -> None:
    person, trigger = await _snapshot(async_session, test_user)
    async with AsyncSession(async_engine, expire_on_commit=False) as writer:
        await _change(writer, person, change)
    assert not await runs._notify(person, trigger, run_id="weather-review", now=NOW)
    delivery_boundaries.assert_not_awaited()
    assert (
        await async_session.scalar(
            select(WeatherAlertFiring.id).where(WeatherAlertFiring.user_id == test_user.id)
        )
        is None
    )


async def test_operator_withdrawal_after_the_read_prevents_delivery(
    async_session: AsyncSession,
    test_user: User,
    delivery_boundaries: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    person, trigger = await _snapshot(async_session, test_user)
    monkeypatch.setattr(runs, "is_capability_enabled", AsyncMock(return_value=False))
    assert not await runs._notify(person, trigger, run_id="weather-review", now=NOW)
    delivery_boundaries.assert_not_awaited()


@pytest.mark.parametrize("withdrawn", [True, False])
async def test_official_alert_rechecks_its_current_level_and_expiration(
    async_session: AsyncSession,
    test_user: User,
    delivery_boundaries: AsyncMock,
    withdrawn: bool,
) -> None:
    person, _ = await _snapshot(async_session, test_user)
    trigger = OfficialTrigger(
        {
            "severity": "SEVERE",
            "end": int((NOW + timedelta(hours=1) if withdrawn else NOW).timestamp()),
        },
        AlertPlace.HOME,
        "official:review",
    )
    if withdrawn:
        await WeatherAlertService(async_session).update_preferences(
            test_user.id, WeatherAlertPreferencesUpdate(official_level=OfficialLevel.EXTREME)
        )
        await async_session.commit()
    assert not await runs._notify(person, trigger, run_id="weather-review", now=NOW)
    delivery_boundaries.assert_not_awaited()
