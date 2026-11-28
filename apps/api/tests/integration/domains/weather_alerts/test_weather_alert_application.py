"""The assistant's weather alert acts on real PostgreSQL: exact drafts, locked writes.

Each act prepares a draft showing what is and what will be, writes nothing before
approval, and at execution refuses (a conflict) whatever changed since — a rule
edited in the settings meanwhile, preferences changed, the rule count filled.
A creation keeps the approved command's identity; the operator's switch closes
every act.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import patch

import pytest
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import AuthorizationError, ResourceConflictError, ResourceNotFoundError
from src.domains.agents.application.weather_alert_schemas import (
    WeatherAlertPreferencesPatch,
    WeatherAlertRuleChanges,
    WeatherAlertRuleConfiguration,
    WeatherAlertRuleDeleteRequest,
    WeatherAlertRuleUpdateRequest,
)
from src.domains.agents.application.weather_alerts import (
    execute_weather_alert_preferences,
    execute_weather_alert_rule_creation,
    execute_weather_alert_rule_removal,
    execute_weather_alert_rule_update,
    prepare_weather_alert_preferences,
    prepare_weather_alert_rule_creation,
    prepare_weather_alert_rule_removal,
    prepare_weather_alert_rule_update,
    read_weather_alerts,
)
from src.domains.agents.tools.application_weather_alert_tools import (
    create_lia_weather_alert_rule_tool,
)
from src.domains.users.models import User
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.domains.weather_alerts.models import WeatherAlertRule
from src.domains.weather_alerts.schemas import (
    WeatherAlertPreferencesUpdate,
    WeatherAlertRuleCreate,
    WeatherAlertRuleUpdate,
)
from src.domains.weather_alerts.service import WeatherAlertService
from src.domains.weather_alerts.vocabulary import AlertMetric, OfficialLevel
from tests.fixtures.factories import UserFactory
from tests.helpers.runtime_context import make_tool_runtime
from tests.integration.application_runtime_context import installed_runtime_context

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("agent_registry")]


@pytest.fixture(autouse=True)
def _switches_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "application_tools_enabled", True)
    monkeypatch.setattr(settings, "weather_alerts_enabled", True)


async def _person(db: AsyncSession) -> User:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user


def _frost(**overrides: object) -> WeatherAlertRuleConfiguration:
    values: dict[str, object] = {
        "name": "Gel matinal",
        "metric": "temperature",
        "operator": "lte",
        "threshold": 0.0,
        "window": "next_24h",
        "place": "all",
        "severity": "warning",
        "enabled": True,
        **overrides,
    }
    return WeatherAlertRuleConfiguration.model_validate(values)


async def _stored_rule(db: AsyncSession, user: User) -> WeatherAlertRule:
    rule = await WeatherAlertService(db).create_rule(
        user.id, WeatherAlertRuleCreate.model_validate(_frost().model_dump(mode="json"))
    )
    await db.flush()
    return rule


async def _rule_count(db: AsyncSession, user: User) -> int:
    total = await db.scalar(
        select(func.count())
        .select_from(WeatherAlertRule)
        .where(WeatherAlertRule.user_id == user.id)
    )
    return int(total or 0)


async def test_the_read_is_the_settings_overview(async_session: AsyncSession) -> None:
    user = await _person(async_session)
    await _stored_rule(async_session, user)
    overview = await read_weather_alerts(async_session, user.id)
    assert [rule.name for rule in overview.rules] == ["Gel matinal"]
    assert overview.max_rules == settings.weather_alerts_max_rules


async def test_a_creation_keeps_its_approved_identity_and_writes_only_at_execution(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    draft = await prepare_weather_alert_rule_creation(async_session, user.id, _frost())
    assert draft.before == {"weather_alert_rule_to_create": None}
    assert await _rule_count(async_session, user) == 0

    receipt = PreferenceWriteReceipt()
    await execute_weather_alert_rule_creation(async_session, user.id, draft, receipt)

    created = await async_session.get(WeatherAlertRule, draft.command_id)
    assert receipt.committed and created is not None and created.name == "Gel matinal"


async def test_a_creation_is_refused_once_the_rule_count_filled_meanwhile(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await _person(async_session)
    monkeypatch.setattr(settings, "weather_alerts_max_rules", 1)
    draft = await prepare_weather_alert_rule_creation(async_session, user.id, _frost())
    await _stored_rule(async_session, user)  # The settings took the last place.

    with pytest.raises(ResourceConflictError):
        await execute_weather_alert_rule_creation(
            async_session, user.id, draft, PreferenceWriteReceipt()
        )
    assert await _rule_count(async_session, user) == 1
    # And a full count is said at preparation already.
    with pytest.raises(ResourceConflictError):
        await prepare_weather_alert_rule_creation(async_session, user.id, _frost())


async def test_an_update_shows_before_and_after_and_writes_the_merged_rule(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    rule = await _stored_rule(async_session, user)
    request = WeatherAlertRuleUpdateRequest(
        rule_id=rule.id, changes=WeatherAlertRuleChanges(threshold=-3.0, enabled=False)
    )
    draft = await prepare_weather_alert_rule_update(async_session, user.id, request)
    before = draft.before["weather_alert_rule"]
    after = draft.after["weather_alert_rule"]
    assert isinstance(before, dict) and isinstance(after, dict)
    assert (before["threshold"], before["enabled"]) == (0.0, True)
    assert (after["threshold"], after["enabled"]) == (-3.0, False)

    await execute_weather_alert_rule_update(async_session, user.id, draft, PreferenceWriteReceipt())
    await async_session.refresh(rule)
    assert (rule.threshold, rule.enabled, rule.name) == (-3.0, False, "Gel matinal")


async def test_an_update_of_a_rule_changed_meanwhile_is_a_conflict(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    rule = await _stored_rule(async_session, user)
    request = WeatherAlertRuleUpdateRequest(
        rule_id=rule.id, changes=WeatherAlertRuleChanges(threshold=-3.0)
    )
    draft = await prepare_weather_alert_rule_update(async_session, user.id, request)
    await WeatherAlertService(async_session).update_rule(
        user.id, rule.id, WeatherAlertRuleUpdate(name="Gel tardif")
    )
    await async_session.flush()

    with pytest.raises(ResourceConflictError):
        await execute_weather_alert_rule_update(
            async_session, user.id, draft, PreferenceWriteReceipt()
        )
    await async_session.refresh(rule)
    assert (rule.threshold, rule.name) == (0.0, "Gel tardif")


async def test_an_update_that_changes_nothing_or_leaves_the_bounds_is_refused(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    rule = await _stored_rule(async_session, user)
    with pytest.raises(ValueError):
        await prepare_weather_alert_rule_update(
            async_session,
            user.id,
            WeatherAlertRuleUpdateRequest(
                rule_id=rule.id, changes=WeatherAlertRuleChanges(threshold=0.0)
            ),
        )
    # A humidity cannot be −5 %: the MERGED rule is checked.
    with pytest.raises(ValidationError):
        await prepare_weather_alert_rule_update(
            async_session,
            user.id,
            WeatherAlertRuleUpdateRequest(
                rule_id=rule.id,
                changes=WeatherAlertRuleChanges(metric=AlertMetric.HUMIDITY, threshold=-5.0),
            ),
        )


async def test_a_deletion_removes_the_rule_it_showed_and_no_other(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    rule = await _stored_rule(async_session, user)
    stranger = await _person(async_session)
    with pytest.raises(ResourceNotFoundError):
        await prepare_weather_alert_rule_removal(
            async_session, stranger.id, WeatherAlertRuleDeleteRequest(rule_id=rule.id)
        )

    draft = await prepare_weather_alert_rule_removal(
        async_session, user.id, WeatherAlertRuleDeleteRequest(rule_id=rule.id)
    )
    assert draft.after == {"weather_alert_rule_to_delete": None}
    await execute_weather_alert_rule_removal(
        async_session, user.id, draft, PreferenceWriteReceipt()
    )
    assert await _rule_count(async_session, user) == 0


async def test_a_deletion_of_a_rule_changed_meanwhile_is_a_conflict(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    rule = await _stored_rule(async_session, user)
    draft = await prepare_weather_alert_rule_removal(
        async_session, user.id, WeatherAlertRuleDeleteRequest(rule_id=rule.id)
    )
    await WeatherAlertService(async_session).update_rule(
        user.id, rule.id, WeatherAlertRuleUpdate(enabled=False)
    )
    await async_session.flush()
    with pytest.raises(ResourceConflictError):
        await execute_weather_alert_rule_removal(
            async_session, user.id, draft, PreferenceWriteReceipt()
        )
    assert await _rule_count(async_session, user) == 1


async def test_preferences_change_only_what_was_named_and_never_over_a_newer_value(
    async_session: AsyncSession,
) -> None:
    user = await _person(async_session)
    patch_ = WeatherAlertPreferencesPatch(
        weather_alerts_enabled=True, weather_alerts_official_level=OfficialLevel.EXTREME
    )
    draft = await prepare_weather_alert_preferences(async_session, user.id, patch_)
    assert draft.before == {
        "weather_alerts_enabled": False,
        "weather_alerts_official_level": "severe",
    }
    await execute_weather_alert_preferences(async_session, user.id, draft, PreferenceWriteReceipt())
    saved = await WeatherAlertService(async_session).get_preferences(user.id)
    assert (saved.enabled, saved.official_level, saved.notify_start_hour) == (
        True,
        OfficialLevel.EXTREME,
        7,
    )

    stale = await prepare_weather_alert_preferences(
        async_session, user.id, WeatherAlertPreferencesPatch(weather_alerts_notify_start_hour=6)
    )
    await WeatherAlertService(async_session).update_preferences(
        user.id, WeatherAlertPreferencesUpdate(notify_start_hour=9)
    )
    await async_session.flush()
    with pytest.raises(ResourceConflictError):
        await execute_weather_alert_preferences(
            async_session, user.id, stale, PreferenceWriteReceipt()
        )
    assert (
        await WeatherAlertService(async_session).get_preferences(user.id)
    ).notify_start_hour == 9


async def test_the_operators_switch_closes_every_act(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await _person(async_session)
    rule = await _stored_rule(async_session, user)
    draft = await prepare_weather_alert_rule_removal(
        async_session, user.id, WeatherAlertRuleDeleteRequest(rule_id=rule.id)
    )
    monkeypatch.setattr(settings, "weather_alerts_enabled", False)
    with pytest.raises(AuthorizationError):
        await prepare_weather_alert_rule_creation(async_session, user.id, _frost())
    with pytest.raises(AuthorizationError):
        await execute_weather_alert_rule_removal(
            async_session, user.id, draft, PreferenceWriteReceipt()
        )
    assert await _rule_count(async_session, user) == 1


async def test_the_creation_tool_proposes_and_writes_nothing(async_session: AsyncSession) -> None:
    user = await _person(async_session)

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    with (
        installed_runtime_context(user_id=user.id, language="fr"),
        patch("src.domains.agents.tools.application_weather_alert_tools.get_db_context", session),
    ):
        runtime = make_tool_runtime(user_id=user.id, store=InMemoryStore())
        result = await create_lia_weather_alert_rule_tool.coroutine(
            configuration=_frost(), runtime=runtime
        )
    assert result.success is True
    assert await _rule_count(async_session, user) == 0
