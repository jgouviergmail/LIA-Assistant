"""Two real SQL writers must preserve the published cap and merged rule bounds."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import StructuredValidationError
from src.domains.users.models import User
from src.domains.weather_alerts.models import WeatherAlertRule
from src.domains.weather_alerts.schemas import WeatherAlertRuleCreate, WeatherAlertRuleUpdate
from src.domains.weather_alerts.service import WeatherAlertService
from src.domains.weather_alerts.vocabulary import (
    METRIC_SPECS,
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    threshold_within_bounds,
)
from src.infrastructure.async_utils import cancel_and_join
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration

Mutation = Callable[[WeatherAlertService], Awaitable[WeatherAlertRule]]


def _rule(name: str) -> WeatherAlertRuleCreate:
    return WeatherAlertRuleCreate(
        name=name,
        metric=AlertMetric.WIND_GUST,
        operator=AlertOperator.AT_LEAST,
        threshold=METRIC_SPECS[AlertMetric.WIND_GUST].minimum,
        window=AlertWindow.NEXT_24H,
        place=AlertPlace.HOME,
        severity=AlertSeverity.WARNING,
    )


async def _second_writer(engine: AsyncEngine, mutation: Mutation, pid: asyncio.Future[int]) -> bool:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        backend_pid = await db.scalar(text("SELECT pg_backend_pid()"))
        assert isinstance(backend_pid, int)
        pid.set_result(backend_pid)
        try:
            await mutation(WeatherAlertService(db))
            await db.commit()
            return True
        except StructuredValidationError:
            await db.rollback()
            return False


async def _race(first: AsyncSession, engine: AsyncEngine, mutation: Mutation) -> bool:
    """Release the first write only once PostgreSQL sees the competing write."""
    pid: asyncio.Future[int] = asyncio.get_running_loop().create_future()
    contender = asyncio.create_task(_second_writer(engine, mutation, pid))
    try:
        backend_pid = await pid
        async with asyncio.timeout(5):
            while not contender.done():
                async with AsyncSession(engine) as observer:
                    blocked = await observer.scalar(
                        text("SELECT cardinality(pg_blocking_pids(:pid)) > 0"),
                        {"pid": backend_pid},
                    )
                if blocked:
                    break
                await asyncio.sleep(0.01)
        await first.commit()
        return await contender
    finally:
        await first.rollback()
        if not contender.done():
            await cancel_and_join(contender)


async def _create(service: WeatherAlertService, owner: UUID) -> WeatherAlertRule:
    return await service.create_rule(owner, _rule("Concurrent rule"))


async def test_two_settings_writes_cannot_both_take_the_last_rule_slot(
    async_session: AsyncSession, async_engine: AsyncEngine, test_user: User
) -> None:
    owner = test_user.id
    maximum = settings.weather_alerts_max_rules
    assert maximum > 0
    service = WeatherAlertService(async_session)
    for index in range(maximum - 1):
        await service.create_rule(owner, _rule(f"Existing rule {index}"))
    await async_session.commit()

    async with AsyncSession(async_engine, expire_on_commit=False) as first:
        await _create(WeatherAlertService(first), owner)
        accepted = await _race(first, async_engine, lambda other: _create(other, owner))

    assert accepted is False
    assert await service.rules.count_for_user(owner) == maximum


async def test_concurrent_partial_updates_revalidate_the_current_metric_and_threshold(
    async_session: AsyncSession, async_engine: AsyncEngine, test_user: User
) -> None:
    owner = test_user.id
    rule = await _create(WeatherAlertService(async_session), owner)
    identity = rule.id
    await async_session.commit()

    async def change_metric(service: WeatherAlertService) -> WeatherAlertRule:
        return await service.update_rule(
            owner, identity, WeatherAlertRuleUpdate(metric=AlertMetric.UV_INDEX)
        )

    async with AsyncSession(async_engine, expire_on_commit=False) as first:
        await WeatherAlertService(first).update_rule(
            owner,
            identity,
            WeatherAlertRuleUpdate(threshold=METRIC_SPECS[AlertMetric.WIND_GUST].maximum),
        )
        accepted = await _race(first, async_engine, change_metric)

    await async_session.refresh(rule)
    assert threshold_within_bounds(rule.metric, rule.threshold)
    assert accepted is False
