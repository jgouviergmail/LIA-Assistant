"""Recording one tick of a routine at its result (ADR-265).

The executor has five exits — success, failure, condition skipped, proposed,
HITL skipped — and each one ends with a row here, in the SAME transaction as
the routine's own marking. One function for the five, so an exit added later
cannot forget the history the way it could not forget the re-arm.

Two rules that are structural, not stylistic:

- **The row is written inside a savepoint.** A failed INSERT poisons a
  PostgreSQL transaction, and the commit that follows carries the routine's
  ``mark_execution_success``: losing THAT to a history write would re-run the
  routine after stale recovery. ``begin_nested`` confines the failure to the
  savepoint (pinned by ``tests/integration/test_begin_nested_contract.py``),
  and the failure is logged, never raised.
- **The served slot is derived, never passed.** :func:`served_slot` reads the
  due instant captured BEFORE the re-arm mutated it, so a due run serves its
  due instant and a manual run serves the day's slot only once that slot has
  passed. A condition routine has no slot to serve (ADR-322): its run serves
  the CHECK that fired — its own start, whoever asked for the check — which is
  what places it on the week and what its daily cap counts.
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.recurrence import served_slot
from src.core.time_utils import now_utc
from src.domains.scheduled_actions.models import (
    ScheduledAction,
    ScheduledActionRun,
    ScheduledRunOutcome,
)
from src.domains.scheduled_actions.run_repository import ScheduledActionRunRepository
from src.infrastructure.database.errors import database_error_fields

logger = structlog.get_logger(__name__)


async def fired_its_daily_share(db: AsyncSession, action: ScheduledAction, now: datetime) -> bool:
    """Whether a condition routine already fired its daily share (ADR-322).

    Counted from the run history, since the local midnight of the routine's
    day: the history is the record of what ran, and a second counter beside it
    would be a second answer to the same question.

    Args:
        db: The tick's session.
        action: The routine.
        now: The tick's start (UTC).

    Returns:
        True once ``scheduled_actions_condition_max_fires_per_day`` fires happened.
    """
    tz = ZoneInfo(action.user_timezone)
    local_midnight = datetime.combine(now.astimezone(tz).date(), datetime.min.time(), tz)
    fires = await ScheduledActionRunRepository(db).count_fires_since(
        action.id, local_midnight.replace(fold=0).astimezone(UTC)
    )
    return fires >= settings.scheduled_actions_condition_max_fires_per_day


def is_manual_run(due_at: datetime | None, started_at: datetime) -> bool:
    """Whether the person started this run, rather than a due slot.

    Read by the run row (``manual``) and by the failure notice: a run the
    person asked for is waited for, so it always says how it ended.

    Args:
        due_at: ``action.next_trigger_at`` captured BEFORE any re-arm, or
            ``None`` when nothing was pending.
        started_at: When the tick started (UTC).

    Returns:
        True when no slot was due: none pending at all, or one still ahead.
    """
    return due_at is None or due_at > started_at


async def record_run(
    db: AsyncSession,
    action: ScheduledAction,
    *,
    due_at: datetime | None,
    started_at: datetime,
    outcome: ScheduledRunOutcome,
    attempts: int,
    error: str | None = None,
    run_id: str | None = None,
) -> ScheduledActionRun | None:
    """Write the run row for the tick that just ended.

    Args:
        db: The executor's session — the row joins ITS transaction.
        action: The routine, as loaded at the start of the tick.
        due_at: ``action.next_trigger_at`` captured BEFORE any re-arm, or
            ``None`` when the series was already over (a manual run).
        started_at: When the tick started (UTC).
        outcome: How it ended.
        attempts: Pipeline attempts made; 0 when the pipeline never ran.
        error: The failure message, if any.
        run_id: The turn the pipeline ran (ADR-375): what the routine consulted
            is then read from the registers by this id. ``None`` when the
            pipeline never started.

    Returns:
        The row, or ``None`` when the write failed — logged, the routine's own
        marking untouched.
    """
    try:
        # Inside the guard too: the success branch of the executor calls this
        # from within its retry loop, where an unexpected raise would be read
        # as an execution failure and mark the routine failed.
        schedule = action.recurrence_spec
        slot_at = (
            started_at
            if schedule is None
            else served_slot(schedule, action.user_timezone, due_at=due_at, now=started_at)
        )
        async with db.begin_nested():
            return await ScheduledActionRunRepository(db).record(
                scheduled_action_id=action.id,
                user_id=action.user_id,
                slot_at=slot_at,
                started_at=started_at,
                ended_at=now_utc(),
                outcome=outcome,
                attempts=attempts,
                manual=is_manual_run(due_at, started_at),
                error=error,
                run_id=run_id,
            )
    except Exception as exc:
        # The history is a record of the routine, never a gate on it: the
        # marking that follows must still commit.
        # Facts only (ADR-317): an error's text may quote the row it refused.
        logger.warning(
            "scheduled_action_run_record_failed",
            action_id=str(action.id),
            outcome=outcome.value,
            error_type=type(exc).__name__,
            **database_error_fields(exc),
        )
        return None
