"""Weather alert persistence, proven on PostgreSQL.

A fact is claimed ONCE per person (two claims race on the unique key, one wins),
settled once (a late settle never rewrites an outcome), preferences are created
at the first change and merged after, the cap and the bounds are enforced, a
deleted rule leaves its notified facts, and an account's deletion removes all.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import CursorResult, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User
from src.domains.weather_alerts.models import (
    FiringKind,
    FiringStatus,
    WeatherAlertFiring,
    WeatherAlertRule,
)
from src.domains.weather_alerts.repository import (
    WeatherAlertFiringRepository,
    WeatherAlertPreferencesRepository,
)
from src.domains.weather_alerts.schemas import (
    WeatherAlertPreferencesUpdate,
    WeatherAlertRuleCreate,
    WeatherAlertRuleUpdate,
)
from src.domains.weather_alerts.service import WeatherAlertService
from src.domains.weather_alerts.vocabulary import (
    METRIC_SPECS,
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    OfficialLevel,
)
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration


async def _person(db: AsyncSession) -> User:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user


def _rule(**overrides: object) -> WeatherAlertRuleCreate:
    values: dict[str, object] = {
        "name": "Vigilance gel",
        "metric": AlertMetric.TEMPERATURE,
        "operator": AlertOperator.AT_MOST,
        "threshold": 2.0,
        "window": AlertWindow.NEXT_24H,
        "place": AlertPlace.EVERYWHERE,
        "severity": AlertSeverity.CRITICAL,
        **overrides,
    }
    return WeatherAlertRuleCreate.model_validate(values)


def _firing(user: User, key: str, rule_id: object = None) -> dict[str, object]:
    return {
        "user_id": user.id,
        "rule_id": rule_id,
        "kind": FiringKind.RULE,
        "dedup_key": key,
        "place": AlertPlace.HOME,
        "severity": "critical",
        "title": "Vigilance gel",
        "metric": AlertMetric.TEMPERATURE,
        "operator": AlertOperator.AT_MOST,
        "threshold": 2.0,
        "observed": 0.5,
        "event_at": datetime(2026, 11, 21, 5, tzinfo=UTC),
    }


async def test_a_fact_is_claimed_once_and_settled_once(async_session: AsyncSession) -> None:
    user = await _person(async_session)
    repo = WeatherAlertFiringRepository(async_session)
    first = await repo.claim(_firing(user, "rule:x:home:2026-11-21"))
    second = await repo.claim(_firing(user, "rule:x:home:2026-11-21"))
    assert first is not None and second is None
    assert await repo.settle(first, FiringStatus.DELIVERED) is True
    # A late or repeated settle never rewrites the outcome.
    assert await repo.settle(first, FiringStatus.FAILED) is False
    row = await async_session.get(WeatherAlertFiring, first)
    assert row is not None
    await async_session.refresh(row)
    assert row.status is FiringStatus.DELIVERED and row.settled_at is not None
    # Another person's identical key is theirs to claim.
    other = await _person(async_session)
    assert await repo.claim(_firing(other, "rule:x:home:2026-11-21")) is not None


async def test_preferences_are_created_at_the_first_change_and_merged_after(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    service = WeatherAlertService(async_session)
    assert (await service.get_preferences(user.id)).enabled is False
    changed = await service.update_preferences(
        user.id, WeatherAlertPreferencesUpdate(enabled=True, notify_start_hour=6)
    )
    assert (changed.enabled, changed.notify_start_hour, changed.notify_end_hour) == (True, 6, 22)
    merged = await service.update_preferences(
        user.id, WeatherAlertPreferencesUpdate(official_level=OfficialLevel.EXTREME)
    )
    assert (merged.enabled, merged.notify_start_hour, merged.official_level) == (
        True,
        6,
        OfficialLevel.EXTREME,
    )
    ids = await WeatherAlertPreferencesRepository(async_session).enabled_user_ids(
        after=None, limit=1000
    )
    assert user.id in ids


async def test_the_overview_publishes_every_bound_its_validators_enforce(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ADR-184: what a validator can refuse, the form filling it can read.
    user = await _person(async_session)
    monkeypatch.setattr(settings, "weather_alerts_max_rules", 3)
    overview = await WeatherAlertService(async_session).overview(user)
    assert overview.max_rules == 3
    assert {spec.metric: (spec.minimum, spec.maximum) for spec in overview.metrics} == {
        metric: (spec.minimum, spec.maximum) for metric, spec in METRIC_SPECS.items()
    }
    _rule(name="x" * overview.name_max_length)
    with pytest.raises(ValidationError):
        _rule(name="x" * (overview.name_max_length + 1))


async def test_the_rule_count_is_capped(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await _person(async_session)
    monkeypatch.setattr(settings, "weather_alerts_max_rules", 2)
    service = WeatherAlertService(async_session)
    await service.create_rule(user.id, _rule())
    await service.create_rule(user.id, _rule(name="Pluie"))
    with pytest.raises(BaseAPIException) as refused:
        await service.create_rule(user.id, _rule(name="Une de trop"))
    assert refused.value.status_code == 422


async def test_a_merged_threshold_outside_its_new_measure_is_refused(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    service = WeatherAlertService(async_session)
    rule = await service.create_rule(user.id, _rule(threshold=-30.0))
    # -30 is a temperature, never a chance of rain.
    with pytest.raises(BaseAPIException) as refused:
        await service.update_rule(
            user.id, rule.id, WeatherAlertRuleUpdate(metric=AlertMetric.PRECIPITATION_PROBABILITY)
        )
    assert refused.value.status_code == 422
    changed = await service.update_rule(
        user.id,
        rule.id,
        WeatherAlertRuleUpdate(metric=AlertMetric.PRECIPITATION_PROBABILITY, threshold=60.0),
    )
    assert (changed.metric, changed.threshold) == (AlertMetric.PRECIPITATION_PROBABILITY, 60.0)


async def test_another_persons_rule_is_not_found(async_session: AsyncSession) -> None:
    owner, stranger = await _person(async_session), await _person(async_session)
    service = WeatherAlertService(async_session)
    rule = await service.create_rule(owner.id, _rule())
    for act in (
        service.update_rule(stranger.id, rule.id, WeatherAlertRuleUpdate(enabled=False)),
        service.delete_rule(stranger.id, rule.id),
        service.delete_rule(owner.id, uuid4()),
    ):
        with pytest.raises(BaseAPIException) as refused:
            await act
        assert refused.value.status_code == 404


async def test_a_deleted_rule_leaves_its_notified_facts(async_session: AsyncSession) -> None:
    user = await _person(async_session)
    service = WeatherAlertService(async_session)
    rule = await service.create_rule(user.id, _rule())
    firing_id = await WeatherAlertFiringRepository(async_session).claim(
        _firing(user, "rule:y:home:2026-11-21", rule.id)
    )
    await service.delete_rule(user.id, rule.id)
    await async_session.flush()
    row = await async_session.get(WeatherAlertFiring, firing_id)
    assert row is not None
    await async_session.refresh(row)
    assert row.rule_id is None and row.title == "Vigilance gel"
    page = await service.history(user.id, limit=10, offset=0)
    assert page.total == 1 and page.items[0].id == firing_id


async def test_the_account_purge_removes_rules_preferences_and_facts(
    async_session: AsyncSession,
) -> None:
    """The account deletion SOFT-deletes the users row: no cascade fires, so the
    purge's own statements must remove every weather alert row, in an order the
    foreign keys accept."""
    user = await _person(async_session)
    service = WeatherAlertService(async_session)
    rule = await service.create_rule(user.id, _rule())
    await service.update_preferences(user.id, WeatherAlertPreferencesUpdate(enabled=True))
    await WeatherAlertFiringRepository(async_session).claim(
        _firing(user, "rule:z:home:2026-11-21", rule.id)
    )
    purged = {}
    for name, statement in build_purge_statements(user.id):
        result = await async_session.execute(statement)
        assert isinstance(result, CursorResult)
        purged[name] = result.rowcount
    assert (
        purged["weather_alert_firings"],
        purged["weather_alert_rules"],
        purged["weather_alert_preferences"],
    ) == (1, 1, 1)
    rules = await async_session.scalars(
        select(WeatherAlertRule).where(WeatherAlertRule.user_id == user.id)
    )
    firings = await async_session.scalars(
        select(WeatherAlertFiring).where(WeatherAlertFiring.user_id == user.id)
    )
    assert list(rules) == [] and list(firings) == []
    assert await WeatherAlertPreferencesRepository(async_session).get_for_user(user.id) is None
