"""The feed's routines (ADR-422): the runs that FIRED in the window, and the next ones within +24 h.

A read model over the routines' tables, like the activity timeline (the routines' repository is
frozen at its audited size): a run is a card when it fired — the outcomes the routines' own
daily cap counts (``FIRED_OUTCOMES``: answered, failed, proposed); a skip spent nothing and
bothered nobody. An upcoming routine is its NEXT occurrence only (an hourly routine is one card,
not twenty-four), keyed by that instant so the following occurrence is a new card. A routine
watching a condition or a webhook has no clock: only its runs show. Always offered: routines are
always wired. A card opens the routines' settings.
"""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import ColumnElement, Select, func, select

from src.domains.feed.constants import FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import clipped
from src.domains.scheduled_actions.models import (
    ScheduledAction,
    ScheduledActionRun,
    TriggerKind,
)
from src.domains.scheduled_actions.run_repository import FIRED_OUTCOMES
from src.infrastructure.database.session import get_db_context

_ROUTINES = FeedTarget(type="routines")


def fired_runs_stmt(
    user_id: UUID, since: datetime, cap: int
) -> Select[tuple[ScheduledActionRun, str]]:
    """The account's fired runs started since ``since``, the newest first, with their routine's title."""
    return (
        select(ScheduledActionRun, ScheduledAction.title)
        .join(ScheduledAction, ScheduledAction.id == ScheduledActionRun.scheduled_action_id)
        .where(*_fired(user_id, since))
        .order_by(ScheduledActionRun.started_at.desc(), ScheduledActionRun.id.asc())
        .limit(cap)
    )


def _fired(user_id: UUID, since: datetime) -> tuple[ColumnElement[bool], ...]:
    return (
        ScheduledActionRun.user_id == user_id,
        ScheduledActionRun.started_at >= since,
        ScheduledActionRun.outcome.in_(FIRED_OUTCOMES),
    )


def upcoming_stmt(user_id: UUID, now: datetime, until: datetime) -> Select[tuple[ScheduledAction]]:
    """The account's clock routines whose next occurrence falls in ``[now, until]``, soonest first."""
    return (
        select(ScheduledAction)
        .where(*_upcoming(user_id, now, until))
        .order_by(ScheduledAction.next_trigger_at.asc(), ScheduledAction.id.asc())
    )


def _upcoming(user_id: UUID, now: datetime, until: datetime) -> tuple[ColumnElement[bool], ...]:
    return (
        ScheduledAction.user_id == user_id,
        ScheduledAction.is_enabled.is_(True),
        ScheduledAction.trigger_kind == TriggerKind.TIME.value,
        ScheduledAction.next_trigger_at >= now,
        ScheduledAction.next_trigger_at <= until,
    )


def run_card(run: ScheduledActionRun, title: str) -> FeedCardDraft:
    """A fired run's card: the routine's title and how the run ended."""
    return FeedCardDraft(
        kind=FeedKind.ROUTINE,
        item_key=f"run:{run.id}",
        variant="run",
        occurred_at=run.started_at,
        title=clipped(title, FEED_TITLE_MAX_CHARS) or "",
        facts=(FeedFact(label_key="routine_outcome", values={"outcome": run.outcome.value}),),
        target=_ROUTINES,
    )


def next_card(action: ScheduledAction, instant: datetime) -> FeedCardDraft:
    """An upcoming routine's card: its next occurrence, which names the card."""
    return FeedCardDraft(
        kind=FeedKind.ROUTINE,
        item_key=f"next:{action.id}:{instant.isoformat()}",
        variant="next",
        occurred_at=instant,
        title=clipped(action.title, FEED_TITLE_MAX_CHARS) or "",
        facts=(FeedFact(label_key="routine_next", values={"at": instant.isoformat()}),),
        target=_ROUTINES,
    )


class RoutineSource(LocalSource):
    """The routines that fired during the window, and the next ones within the coming hours."""

    kind: ClassVar[FeedKind] = FeedKind.ROUTINE

    async def available(self, ctx: SourceContext) -> bool:
        """Routines are always wired: always offered."""
        return True

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The next occurrences (soonest first), then the fired runs (newest first), with their total."""
        user_id = ctx.user.id
        async with get_db_context() as db:
            upcoming = list(
                (
                    await db.execute(
                        upcoming_stmt(user_id, ctx.now, ctx.upcoming_until).limit(ctx.cap)
                    )
                ).scalars()
            )
            upcoming_total = await db.scalar(
                select(func.count())
                .select_from(ScheduledAction)
                .where(*_upcoming(user_id, ctx.now, ctx.upcoming_until))
            )
            runs = (await db.execute(fired_runs_stmt(user_id, ctx.since, ctx.cap))).all()
            runs_total = await db.scalar(
                select(func.count())
                .select_from(ScheduledActionRun)
                .where(*_fired(user_id, ctx.since))
            )
        drafts = [
            next_card(action, action.next_trigger_at)
            for action in upcoming
            if action.next_trigger_at is not None
        ] + [run_card(run, title) for run, title in runs]
        return capped(self.kind, drafts, int(upcoming_total or 0) + int(runs_total or 0), ctx.cap)
