"""The feed's routines and reminders on real PostgreSQL (ADR-422)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.domains.feed.constants import FeedKind
from src.domains.feed.sources.reminders import ReminderSource
from src.domains.feed.sources.routines import RoutineSource
from src.domains.reminders.models import Reminder
from src.domains.scheduled_actions.models import (
    ScheduledAction,
    ScheduledActionRun,
    ScheduledRunOutcome,
    TriggerKind,
)
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.feed.conftest import SessionFactory, context_for

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
_DAILY = {
    "freq": "daily",
    "interval": 1,
    "anchor_date": "2026-11-01",
    "times": {"mode": "at", "at": [{"hour": 8, "minute": 0}]},
}


async def _routine(sessions: SessionFactory, user: UUID, title: str, **columns: Any) -> UUID:
    values: dict[str, Any] = {"recurrence": _DAILY, "is_enabled": True, **columns}
    async with sessions() as db:
        action = ScheduledAction(
            user_id=user,
            title=title,
            action_prompt="say hello",
            user_timezone="Europe/Paris",
            **values,
        )
        db.add(action)
        await db.flush()
        return action.id


async def _run(
    sessions: SessionFactory,
    user: UUID,
    action: UUID,
    started: datetime,
    outcome: ScheduledRunOutcome,
) -> UUID:
    async with sessions() as db:
        run = ScheduledActionRun(
            scheduled_action_id=action,
            user_id=user,
            slot_at=started,
            started_at=started,
            ended_at=started + timedelta(seconds=30),
            outcome=outcome,
            attempts=1,
            manual=False,
            run_id=str(uuid4()),
        )
        db.add(run)
        await db.flush()
        return run.id


async def test_a_routine_shows_its_fired_runs_and_its_next_occurrence_only(
    sessions: SessionFactory, async_engine: Any, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    soon = await _routine(
        sessions, user, "Météo du matin", next_trigger_at=NOW + timedelta(hours=3)
    )
    await _routine(sessions, user, "Trop loin", next_trigger_at=NOW + timedelta(days=3))
    await _routine(
        sessions, user, "Éteinte", next_trigger_at=NOW + timedelta(hours=1), is_enabled=False
    )
    await _routine(
        sessions,
        user,
        "Sur condition",
        next_trigger_at=None,
        recurrence=None,
        trigger_kind=TriggerKind.CONDITION.value,
        condition_config={"type": "page_change", "url": "https://example.test"},
    )
    fired = await _run(sessions, user, soon, NOW - timedelta(days=1), ScheduledRunOutcome.SUCCESS)
    failed = await _run(sessions, user, soon, NOW - timedelta(days=2), ScheduledRunOutcome.FAILURE)
    await _run(sessions, user, soon, NOW - timedelta(hours=5), ScheduledRunOutcome.SKIPPED_BUSY)
    await _run(sessions, user, soon, NOW - timedelta(days=30), ScheduledRunOutcome.SUCCESS)

    result = await RoutineSource().read(await context_for(sessions, user, NOW), None)

    keys = [card.item_key for card in result.cards]
    assert keys == [
        f"next:{soon}:{(NOW + timedelta(hours=3)).isoformat()}",
        f"run:{fired}",
        f"run:{failed}",
    ]
    assert result.total == 3 and result.status == "used"
    assert result.cards[1].facts[0].values == {"outcome": "success"}
    assert result.cards[0].title == "Météo du matin"


async def test_a_reminder_rings_once_in_the_window_and_its_next_instant_is_a_new_card(
    sessions: SessionFactory, async_engine: Any, committed_user_ids: list[UUID]
) -> None:
    user = await commit_owner(async_engine, committed_user_ids)
    async with sessions() as db:
        soon = Reminder(
            user_id=user,
            content="Appeler le plombier",
            original_message="rappelle-moi d'appeler le plombier",
            recurrence={},
            status="pending",
            trigger_at=NOW + timedelta(hours=2),
            user_timezone="Europe/Paris",
        )
        later = Reminder(
            user_id=user,
            content="Dans trois jours",
            original_message="x",
            recurrence={},
            status="pending",
            trigger_at=NOW + timedelta(days=3),
            user_timezone="Europe/Paris",
        )
        db.add_all([soon, later])
        await db.flush()
        soon_id = soon.id

    result = await ReminderSource().read(await context_for(sessions, user, NOW), None)
    assert [card.item_key for card in result.cards] == [
        f"{soon_id}:{(NOW + timedelta(hours=2)).isoformat()}"
    ]
    assert result.cards[0].kind is FeedKind.REMINDER
    assert result.total == 1
