"""Automation tools — pilot scheduled actions from chat (P11, ADR-140).

Closes the missing link identified by the 2026-07-21 product analysis:
"fais-moi ça tous les matins" could not succeed although the executor
already runs scheduled actions through the full agent pipeline.

Three tools:
- ``create_scheduled_action_tool`` — validates the schedule via the existing
  ``ScheduledActionCreate`` schema and returns a **SCHEDULED_ACTION draft**
  (requires_confirmation, D4 arbitration) — nothing is persisted until the
  user confirms in the HITL card.
- ``list_scheduled_actions_tool`` — read-only listing (exposes real ids so
  toggle can target them).
- ``toggle_scheduled_action_tool`` — compatibility proposal that resolves the
  opposite state once and requires exact human confirmation before any write.

Deletion stays UI-only in v1 (toggle-off covers the need reversibly) —
recorded in ADR-140.

N-07 (ADR-175) boundary: this chat tool creates ``time`` routines only. The
schema fields it omits (``trigger_kind``, ``condition_config``,
``requires_approval``, ``notify_only_when_new``) are additive with time defaults, so a chat-created
routine and a studio-created one are the SAME object — the studio is simply
where the legacy time routine can be edited. The native `create_lia_routine_tool`
now authors both clocks through the Studio's strict configuration contract;
this compatibility signature retains its time-only recurrence transcription.

The LISTING reads both kinds (ADR-322): a condition routine has no schedule,
so it is described by the system's check cadence and carries no next run — its
trigger is the next CHECK, and « next run in 6 minutes » would announce a run
that only happens if the awaited fact does.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.exceptions import AuthorizationError
from src.core.i18n import resolve_language
from src.core.recurrence import (
    RecurrenceError,
    RecurrenceSpec,
    describe,
    recurrence_from_parameters,
)
from src.core.time_utils import now_utc
from src.domains.agents.application.authorization import load_actor
from src.domains.agents.application.availability import (
    application_access_error_code,
    require_application_tools,
)
from src.domains.agents.constants import AGENT_AUTOMATION
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.drafts.service import DraftService
from src.domains.agents.registry.recurrence_parameters import RECURRENCE_DOCS
from src.domains.agents.tools.decorators import read_tool, with_user_preferences, write_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import (
    parse_user_id,
    validate_runtime_config,
)
from src.domains.scheduled_actions.recurrence_limits import routine_recurrence_limits
from src.domains.scheduled_actions.schemas import ScheduledActionCreate
from src.domains.scheduled_actions.trigger import TriggerPlan, schedule_sentence
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def require_automation_account(actor_id: UUID) -> None:
    """Legacy proposals use the same current operator and account authority."""
    async with get_db_context() as db:
        await require_application_tools(db)
        await load_actor(db, actor_id)


class ScheduledActionDraftInput(BaseModel):
    """Content of a SCHEDULED_ACTION draft (persisted until user confirmation)."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(description="User-facing title of the automation")
    action_prompt: str = Field(description="Instruction executed by the pipeline")
    recurrence: dict = Field(description="Serialized RecurrenceSpec of the automation")
    user_timezone: str = Field(description="IANA timezone of the schedule")
    schedule_human: str = Field(description="Localized human schedule for the card")


@write_tool(name="create_scheduled_action", agent_name=AGENT_AUTOMATION)
@with_user_preferences
async def create_scheduled_action_tool(
    title: Annotated[str, "Short user-facing title, e.g. 'AI press review'"],
    action_prompt: Annotated[
        str,
        "The instruction LIA will execute on each run, in the user's own words "
        "(e.g. 'give me an AI press review'). Full agent capabilities apply.",
    ],
    repeat: Annotated[str, RECURRENCE_DOCS["repeat"]],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    times: Annotated[list[str] | None, RECURRENCE_DOCS["times"]] = None,
    repeat_every: Annotated[int, RECURRENCE_DOCS["repeat_every"]] = 1,
    weekdays: Annotated[list[int] | None, RECURRENCE_DOCS["weekdays"]] = None,
    month_days: Annotated[list[int] | None, RECURRENCE_DOCS["month_days"]] = None,
    months: Annotated[list[int] | None, RECURRENCE_DOCS["months"]] = None,
    nth_weekday: Annotated[str | None, RECURRENCE_DOCS["nth_weekday"]] = None,
    every_minutes: Annotated[int | None, RECURRENCE_DOCS["every_minutes"]] = None,
    window_start: Annotated[str | None, RECURRENCE_DOCS["window_start"]] = None,
    window_end: Annotated[str | None, RECURRENCE_DOCS["window_end"]] = None,
    until_date: Annotated[str | None, RECURRENCE_DOCS["until_date"]] = None,
    max_occurrences: Annotated[int | None, RECURRENCE_DOCS["max_occurrences"]] = None,
    starting_on: Annotated[str | None, RECURRENCE_DOCS["starting_on"]] = None,
    user_timezone: Annotated[str, InjectedToolArg] = DEFAULT_USER_DISPLAY_TIMEZONE,
    locale: Annotated[str | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Create a recurring automation (returns a confirmation draft).

    The schedule is spoken in the flat vocabulary `RECURRENCE_DOCS` declares and
    `recurrence_from_parameters` translates — the ONE place a spoken schedule
    becomes a `RecurrenceSpec`. The three cron parameters this replaced could
    say "weekdays at one time" and nothing else: no single occurrence, no
    interval, no second time in the same day.

    Args:
        title: Short automation title.
        action_prompt: Instruction executed by the agent pipeline on each run.
        repeat: How the schedule walks the calendar.
        runtime: LangChain tool runtime.
        times: Times of day, `HH:MM`.
        repeat_every: One period out of N.
        weekdays: ISO weekdays for a weekly schedule.
        month_days: Days of month, or -1 for the last.
        months: Months for a yearly schedule.
        nth_weekday: `<nth>:<weekday>` for "the 2nd Tuesday".
        every_minutes: A step inside a window, instead of explicit times.
        window_start: First clock of that window.
        window_end: Last clock of that window.
        until_date: The last day the schedule serves.
        max_occurrences: How many firings the schedule holds.
        starting_on: The day the series starts, and its phase.
        user_timezone: User timezone (injected by @with_user_preferences).
        locale: User language (injected by @with_user_preferences).

    Returns:
        UnifiedToolOutput carrying the draft (requires_confirmation=True),
        or a validation failure the LLM can relay.
    """
    locale = locale or resolve_language()
    config = validate_runtime_config(runtime, "create_scheduled_action_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    try:
        await require_automation_account(parse_user_id(config.user_id))
    except AuthorizationError as exc:
        return UnifiedToolOutput.failure(
            message="Routine access refused.", error_code=application_access_error_code(exc)
        )
    except SQLAlchemyError:
        return UnifiedToolOutput.failure(
            message="Routine proposal unavailable.", error_code="DEPENDENCY_ERROR"
        )

    try:
        recurrence = recurrence_from_parameters(
            repeat=repeat,
            today=now_utc().astimezone(ZoneInfo(user_timezone)).date(),
            times=times,
            repeat_every=repeat_every,
            weekdays=weekdays,
            month_days=month_days,
            months=months,
            nth_weekday=nth_weekday,
            every_minutes=every_minutes,
            window_start=window_start,
            window_end=window_end,
            until_date=until_date,
            max_occurrences=max_occurrences,
            starting_on=starting_on,
        )
        # What a ROUTINE may ask, published in its own manifest and enforced
        # here: the ceiling travels with the caller, never with the engine —
        # the operator's, read through the one reader the form and API share.
        recurrence.validate_against(routine_recurrence_limits())
        data = ScheduledActionCreate(
            title=title, action_prompt=action_prompt, recurrence=recurrence
        )
    except RecurrenceError as exc:
        # Written for the model to relay: it names what could not be read, so
        # the reader is asked again rather than told "invalid schedule".
        return UnifiedToolOutput.failure(message=str(exc), error_code="invalid_schedule")
    except ValidationError as exc:
        errors = exc.errors()
        message = str(errors[0]["msg"]) if errors else "invalid schedule"
        return UnifiedToolOutput.failure(message=message, error_code="invalid_schedule")

    draft_input = ScheduledActionDraftInput(
        title=data.title,
        action_prompt=data.action_prompt,
        recurrence=data.recurrence.model_dump(mode="json"),
        user_timezone=user_timezone,
        schedule_human=describe(data.recurrence, locale),
    )
    return DraftService().create_draft(
        draft_type=DraftType.SCHEDULED_ACTION,
        content=draft_input.model_dump(),
        related_registry_ids=[],
        source_tool="create_scheduled_action_tool",
        user_language=locale,
    )


@read_tool(name="list_scheduled_actions", agent_name=AGENT_AUTOMATION)
@with_user_preferences
async def list_scheduled_actions_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    user_timezone: Annotated[str, InjectedToolArg] = DEFAULT_USER_DISPLAY_TIMEZONE,
    locale: Annotated[str | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """List the user's recurring automations (id, title, schedule, state).

    Args:
        runtime: LangChain tool runtime.
        user_timezone: User timezone (injected).
        locale: User language (injected).

    Returns:
        UnifiedToolOutput with the automations list (real ids for toggling).
    """
    config = validate_runtime_config(runtime, "list_scheduled_actions_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    user_id = parse_user_id(config.user_id)

    from src.domains.scheduled_actions.service import ScheduledActionService

    try:
        async with get_db_context() as db:
            await require_application_tools(db)
            await load_actor(db, user_id)
            actions = await ScheduledActionService(db).list_for_user(user_id)
            items = [_listed(action, locale or resolve_language()) for action in actions]
            await require_application_tools(db)
            await load_actor(db, user_id)
    except AuthorizationError as exc:
        return UnifiedToolOutput.failure(
            message="Routine access refused.", error_code=application_access_error_code(exc)
        )
    except SQLAlchemyError:
        return UnifiedToolOutput.failure(
            message="Routine data unavailable.", error_code="DEPENDENCY_ERROR"
        )

    return UnifiedToolOutput.data_success(
        message=f"{len(items)} automation(s) found",
        structured_data={"automations": items, "count": len(items)},
    )


def _listed(action: Any, language: str) -> dict[str, Any]:
    """One routine as the listing tool shows it to the model.

    Args:
        action: The routine row.
        language: The reader's language, for the schedule sentence.

    Returns:
        Its identity, its clock in words, and its state. A condition routine's
        ``next_trigger_at`` is null: its trigger is a check, not a run; nor
        does a webhook routine announce one: it runs when it is called.
    """
    plan = TriggerPlan.of(action)
    next_run = None if plan.is_condition or plan.is_webhook else action.next_trigger_at
    return {
        "id": str(action.id),
        "title": action.title,
        "trigger_kind": action.trigger_kind,
        "schedule": schedule_sentence(plan, language),
        "is_enabled": action.is_enabled,
        "status": action.status,
        "last_executed_at": (
            action.last_executed_at.isoformat() if action.last_executed_at else None
        ),
        "next_trigger_at": next_run.isoformat() if next_run else None,
    }


@write_tool(name="toggle_scheduled_action", agent_name=AGENT_AUTOMATION)
@with_user_preferences
async def toggle_scheduled_action_tool(
    action_id: Annotated[str, "Automation id from list_scheduled_actions"],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    user_timezone: Annotated[str, InjectedToolArg] = DEFAULT_USER_DISPLAY_TIMEZONE,
    locale: Annotated[str | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Prepare exact confirmation to invert the routine's currently observed state.

    Args:
        action_id: Automation UUID (from the listing tool).
        runtime: LangChain tool runtime.
        user_timezone: User timezone (injected).
        locale: User language (injected).

    Returns:
        Pending proposal only; the source state changes after human confirmation.
    """
    config = validate_runtime_config(runtime, "toggle_scheduled_action_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    user_id = parse_user_id(config.user_id)

    try:
        target = UUID(action_id)
    except ValueError:
        return UnifiedToolOutput.failure(message="invalid automation id", error_code="invalid_id")

    from src.domains.agents.tools.application_routine_tools import routine_state_proposal

    return await routine_state_proposal(user_id, target, None, locale or resolve_language())


async def execute_scheduled_action_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """Execute a confirmed SCHEDULED_ACTION draft: persist the automation.

    Registered in ``draft_executor.ensure_executors_registered()``. Runs on
    its own DB session (same pattern as the telephony executor). The service
    computes ``next_trigger_at`` from the schedule + user timezone and
    enforces the per-user cap.

    Args:
        draft_content: SCHEDULED_ACTION draft content (validated shape).
        user_id: Owner user id.
        deps: ToolDependencies (unused — own session).

    Returns:
        Result dict {"success", "title", "action_id"} on creation.
    """
    from src.domains.scheduled_actions.service import ScheduledActionService

    data = ScheduledActionCreate(
        title=draft_content["title"],
        action_prompt=draft_content["action_prompt"],
        recurrence=RecurrenceSpec.model_validate(draft_content["recurrence"]),
    )
    user_timezone = draft_content.get("user_timezone") or DEFAULT_USER_DISPLAY_TIMEZONE

    async with get_db_context() as db:
        await require_application_tools(db)
        await load_actor(db, user_id)
        service = ScheduledActionService(db)
        action = await service.create(
            user_id=user_id,
            data=data,
            user_timezone=user_timezone,
        )
        await require_application_tools(db)
        await load_actor(db, user_id)
        await db.commit()

    logger.info(
        "scheduled_action_created_from_chat",
        action_id=str(action.id),
        user_id=str(user_id),
    )
    return {"success": True, "title": action.title, "action_id": str(action.id)}
