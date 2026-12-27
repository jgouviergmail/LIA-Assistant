"""
Reminder Tools for LangGraph.

Provides tools for creating, listing, and canceling user reminders.
These are internal tools (no OAuth required) that use the ReminderService.

Architecture:
    Uses @write_tool / @read_tool decorator presets (same as connector tools)
    with @with_user_preferences for centralized user timezone/language injection.
    Although reminders are internal (no external API client), the decorator
    pattern and output format align with the standard ConnectorTool conventions.

Feature (2026-01-26): Relative trigger support
    Added `relative_trigger` parameter for FOR_EACH scenarios where reminder
    time is relative to an event datetime. Format: "ISO_DATETIME|OFFSET|@TIME"
    Examples:
    - "2026-01-27T10:30:00|-1d|@19:00" → day before at 19:00
    - "2026-01-27T10:30:00|-2h" → 2 hours before (keeps original time)

Usage:
    >>> # Tools are registered in the agent's tool catalog
    >>> # User can say "remind me to X in Y"
    >>> # LLM extracts content and datetime, calls create_reminder_tool
"""

import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE, RECURRENCE_REMINDER_LIMITS
from src.core.date_contract import (
    UnreadableDateError,
    local_day_bounds,
    read_moment,
    unreadable_date_message,
)
from src.core.exceptions import AuthorizationError
from src.core.i18n import resolve_language
from src.core.i18n_api_messages import APIMessages
from src.core.i18n_cards import card_label
from src.core.recurrence import RecurrenceError, describe, recurrence_from_parameters
from src.core.time_utils import (
    format_datetime_for_display,
    normalize_user_datetime,
    now_utc,
)
from src.domains.agents.constants import (
    AGENT_REMINDER,
    CONTEXT_DOMAIN_REMINDERS,
)
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
)
from src.domains.agents.registry.recurrence_parameters import RECURRENCE_DOCS
from src.domains.agents.reminders.catalogue_manifests import (
    ON_DAY_DESCRIPTION,
    TRIGGER_DATETIME_DESCRIPTION,
)
from src.domains.agents.tools.decorators import read_tool, with_user_preferences, write_tool
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import (
    parse_user_id,
    validate_runtime_config,
)

if TYPE_CHECKING:
    from src.domains.reminders.models import Reminder

logger = structlog.get_logger(__name__)


def _reminder_schedule(reminder: Reminder, language: str) -> dict[str, str]:
    """One malformed stored schedule must not remove the other pending items."""
    try:
        schedule = describe(reminder.recurrence_spec, language)
    except ValidationError, RecurrenceError:
        logger.warning("reminder_card_schedule_invalid", reminder_id=str(reminder.id))
        schedule = card_label("unavailable", language)
    return {"schedule_human": schedule, "schedule_timezone": reminder.user_timezone}


# =============================================================================
# Constants
# =============================================================================

# Regex pattern for relative_trigger offset parsing
# Matches: -1d, +2h, -30m, +1d, etc.
OFFSET_PATTERN = re.compile(r"^([+-])?(\d+)([dhm])$")
#: What each unit of the offset counts.
_OFFSET_UNITS = {"d": "days", "h": "hours", "m": "minutes"}


# =============================================================================
# Helper Functions
# =============================================================================


class RelativeTriggerError(Exception):
    """Custom exception for relative_trigger parsing errors with i18n support."""

    def __init__(self, error_type: str, value: str) -> None:
        """Initialize with error type and problematic value."""
        self.error_type = error_type
        self.value = value
        super().__init__(f"{error_type}: {value}")


def _parse_relative_trigger(relative_trigger: str, user_timezone: str) -> str:
    """Parse relative_trigger expression and calculate absolute datetime.

    Format: "ISO_DATETIME|OFFSET|@TIME" or "ISO_DATETIME|OFFSET"
    Also supports date-only format for all-day events: "YYYY-MM-DD|OFFSET|@TIME"

    Components:
        - ISO_DATETIME: Base datetime in ISO format (e.g., "2026-01-27T10:30:00")
                        OR date-only for all-day events (e.g., "2026-01-27")
        - OFFSET: Time offset like "-1d" (1 day before), "+2h" (2 hours after), "-30m"
        - @TIME (optional): Override time to specific hour (e.g., "@19:00")
                            REQUIRED for date-only inputs to set a meaningful time

    Args:
        relative_trigger: Expression string in format "ISO|OFFSET|@TIME" or "ISO|OFFSET"
        user_timezone: User's timezone for local time interpretation

    Returns:
        The calculated trigger time, as an ISO datetime carrying its offset

    Raises:
        RelativeTriggerError: If format is invalid or parsing fails
    """
    parts = relative_trigger.split("|")

    if len(parts) < 2 or len(parts) > 3:
        raise RelativeTriggerError("invalid_format", relative_trigger)

    base_datetime_str = parts[0].strip()
    offset_str = parts[1].strip()
    time_override = parts[2].strip() if len(parts) == 3 else None

    tz = ZoneInfo(user_timezone)

    # Parse base datetime
    try:
        # Check if it's a date-only format (all-day event: YYYY-MM-DD)
        date_only_pattern = re.match(r"^\d{4}-\d{2}-\d{2}$", base_datetime_str)

        if date_only_pattern:
            # All-day event: parse as date, set time to midnight in user's timezone
            base_dt = datetime.strptime(base_datetime_str, "%Y-%m-%d")
            base_dt = base_dt.replace(tzinfo=tz)
        else:
            # Parse ISO datetime (handles both with and without timezone)
            normalized = base_datetime_str.replace("Z", "+00:00")
            base_dt = datetime.fromisoformat(normalized)

            if base_dt.tzinfo is None:
                base_dt = base_dt.replace(tzinfo=tz)
            else:
                base_dt = base_dt.astimezone(tz)
    except (ValueError, OverflowError, TypeError) as e:
        raise RelativeTriggerError("invalid_datetime", base_datetime_str) from e

    # Parse and apply offset
    offset_match = OFFSET_PATTERN.match(offset_str)
    if not offset_match:
        raise RelativeTriggerError("invalid_offset", offset_str)

    sign = -1 if offset_match.group(1) == "-" else 1
    unit = _OFFSET_UNITS[offset_match.group(3)]
    try:
        offset = timedelta(**{unit: sign * int(offset_match.group(2))})
        # « One day before » is the same time on the wall; « one hour before », an hour that
        # passes, whatever the clocks do in between (ADR-318).
        result_dt = (
            base_dt + offset
            if unit == "days"
            else (base_dt.astimezone(UTC) + offset).astimezone(tz)
        )
    except (ValueError, OverflowError) as e:
        raise RelativeTriggerError("invalid_offset", offset_str) from e

    # Apply time override if specified
    if time_override:
        time_str = time_override[1:] if time_override.startswith("@") else time_override
        try:
            time_parts = time_str.split(":")
            hour = int(time_parts[0])
            minute = int(time_parts[1]) if len(time_parts) > 1 else 0

            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise RelativeTriggerError("invalid_time", time_override)

            # A time on the wall is its first passage where the clocks show it twice (ADR-380).
            result_dt = result_dt.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
        except (ValueError, IndexError) as e:
            raise RelativeTriggerError("invalid_time", time_override) from e

    # With its offset: where the clocks show an hour twice, it says which one.
    return result_dt.isoformat(timespec="seconds")


# =============================================================================
# Tools
# =============================================================================


@write_tool(name="create_reminder", agent_name=AGENT_REMINDER)
@with_user_preferences
async def create_reminder_tool(
    content: Annotated[str, "What the user wants to be reminded of, summarised."],
    original_message: Annotated[str, "The user's own request, in full."],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    trigger_datetime: Annotated[str | None, TRIGGER_DATETIME_DESCRIPTION] = None,
    relative_trigger: Annotated[
        str | None,
        "FOR_EACH only: a firing relative to an event, 'ISO_DATETIME|OFFSET|@TIME'. "
        "E.g. '$item.start.dateTime|-1d|@19:00' is the day before at 19:00. "
        "Offsets: -1d (days), -2h (hours), -30m (minutes).",
    ] = None,
    repeat: Annotated[str | None, RECURRENCE_DOCS["repeat"]] = None,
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
    """Create a reminder, once or repeating.

    Three ways to say WHEN, and exactly one may be used:

    1. `trigger_datetime` — a single firing at a fixed local date-time.
       "remind me tomorrow at 9" -> trigger_datetime: tomorrow's date, T09:00:00
    2. `repeat` and its companions — a schedule.
       "every morning at 8" -> repeat="daily", times=["08:00"]
    3. `relative_trigger` — FOR_EACH only, a firing relative to an event.

    Sending two of them is refused rather than resolved: they can disagree, and
    the reminder would announce one time and arrive at another.

    Args:
        content: What to remind, summarised.
        original_message: The user's own request, in full.
        runtime: LangChain tool runtime.
        trigger_datetime: A single firing, local ISO date-time.
        relative_trigger: FOR_EACH expression.
        repeat: How the schedule walks the calendar.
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
        UnifiedToolOutput with a confirmation message, or a failure the model
        can relay.
    """
    locale = resolve_language(locale)
    from src.domains.agents.application.reminder_create_schemas import ReminderCreateRequest
    from src.domains.agents.tools.application_reminder_tools import reminder_creation_proposal

    # Validate runtime config
    config = validate_runtime_config(runtime, "create_reminder_tool")
    if isinstance(config, UnifiedToolOutput):
        return config

    try:
        user_id = parse_user_id(config.user_id)

        # Exactly ONE way to say when. Two of them can disagree, and the
        # reminder would then announce one time and arrive at another — the
        # defect the API layer refuses for the same reason (ADR-268).
        repeat = _schedule_of_its_own(
            repeat, instants=(trigger_datetime, relative_trigger), clocks=(times, every_minutes)
        )
        ways = [bool(trigger_datetime), bool(relative_trigger), bool(repeat)]
        if sum(ways) > 1:
            return UnifiedToolOutput.failure(
                message=APIMessages.reminder_trigger_params_conflict(locale),
                error_code="invalid_parameters",
            )
        if not any(ways):
            return UnifiedToolOutput.failure(
                message=APIMessages.reminder_trigger_params_missing(locale),
                error_code="missing_parameters",
            )

        # A SCHEDULE: the armed instant is derived from it by the service, so
        # nothing here computes a second one.
        recurrence = None
        if repeat:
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
                # What a REMINDER may ask — 48 firings a day where a routine
                # gets 12. The ceiling travels with the caller.
                recurrence.validate_against(RECURRENCE_REMINDER_LIMITS)
            except RecurrenceError as exc:
                return UnifiedToolOutput.failure(message=str(exc), error_code="invalid_schedule")

        # Calculate final trigger datetime
        if relative_trigger:
            try:
                final_trigger_datetime = _parse_relative_trigger(relative_trigger, user_timezone)
                logger.info(
                    "relative_trigger_parsed",
                    relative_trigger=relative_trigger,
                    calculated_datetime=final_trigger_datetime,
                    user_timezone=user_timezone,
                )
            except RelativeTriggerError as e:
                return _relative_trigger_refusal(e, relative_trigger, locale)
        elif trigger_datetime:
            final_trigger_datetime = _local_instant(trigger_datetime, user_timezone)
        else:
            # A schedule was given; the service derives the armed instant from
            # it. Nothing here computes a second one.
            final_trigger_datetime = None

        request = ReminderCreateRequest.model_validate(
            {
                "content": content,
                "original_message": original_message,
                "trigger_at": final_trigger_datetime,
                "recurrence": recurrence.model_dump(mode="json") if recurrence else None,
            }
        )
        return await reminder_creation_proposal(user_id, request, locale)
    except UnreadableDateError as unreadable:
        return UnifiedToolOutput.failure(
            message=unreadable_date_message(unreadable.reference, user_timezone),
            error_code="INVALID_INPUT",
        )
    except ValidationError, ValueError:
        return UnifiedToolOutput.failure(
            message="Invalid reminder configuration.", error_code="INVALID_INPUT"
        )
    except Exception as exc:
        logger.error("create_reminder_tool_error", error_type=type(exc).__name__)
        return UnifiedToolOutput.failure(
            message="Reminder proposal unavailable.", error_code="DEPENDENCY_ERROR"
        )


def _relative_trigger_refusal(
    error: RelativeTriggerError, relative_trigger: str, locale: str
) -> UnifiedToolOutput:
    """What is wrong with a relative trigger, said in the person's language."""
    logger.warning(
        "relative_trigger_parse_error",
        relative_trigger=relative_trigger,
        error_type=error.error_type,
        error_value=error.value,
    )
    said = {
        "invalid_format": APIMessages.relative_trigger_invalid_format,
        "invalid_datetime": APIMessages.relative_trigger_invalid_datetime,
        "invalid_offset": APIMessages.relative_trigger_invalid_offset,
        "invalid_time": APIMessages.relative_trigger_invalid_time,
    }
    return UnifiedToolOutput.failure(
        message=said[error.error_type](error.value, locale),
        error_code="invalid_relative_trigger",
    )


def _schedule_of_its_own(
    repeat: str | None, *, instants: Iterable[object], clocks: Iterable[object]
) -> str | None:
    """The frequency that says WHEN, or None where « once » only repeats the instant.

    A planner writes « a single firing » in both fields about one time in three (measured
    2026-12-25): one statement, never two that can disagree. With hours of its own,
    « once » is a schedule and stays one.
    """
    if repeat == "once" and any(instants) and not any(clocks):
        return None
    return repeat


def _local_instant(trigger_datetime: str, user_timezone: str) -> str | None:
    """The instant a one-off reminder names, its hour the person's own.

    Args:
        trigger_datetime: What the model passed.
        user_timezone: The person's timezone.

    Returns:
        The ISO instant with their offset at that date.

    Raises:
        UnreadableDateError: A value that is not ISO 8601 (ADR-310).
    """
    read_moment(trigger_datetime, ZoneInfo(user_timezone))
    return normalize_user_datetime(trigger_datetime.strip(), user_timezone)


def _requested_day(
    on_day: str | None, user_timezone: str
) -> tuple[datetime, datetime] | UnifiedToolOutput | None:
    """The local day a plan asked for, or the refusal of a value nobody can read.

    A day it cannot read is refused with the format and today's date, never
    replaced by « every reminder » (ADR-310).

    Args:
        on_day: What the plan passed, or None.
        user_timezone: The person's timezone.

    Returns:
        The day's ``[since, until)``, None when no day was asked, or the refusal.
    """
    if on_day is None or not on_day.strip():
        return None
    try:
        return local_day_bounds(on_day, ZoneInfo(user_timezone))
    except UnreadableDateError:
        return UnifiedToolOutput.failure(
            message=unreadable_date_message(on_day.strip(), user_timezone),
            error_code="INVALID_INPUT",
        )


def _nothing_pending(day: str | None, locale: str) -> UnifiedToolOutput:
    """Nothing pending — on the day asked, or at all.

    `total` used to be set here and nowhere else: the key existed only when the
    list was empty — the one case it is useless — while the catalogue advertised
    it unconditionally. The non-empty listing exposes its items through the
    registry, so this mirrors that shape and promises nothing more; a day asked
    for is said back.
    """
    if day is not None:
        return UnifiedToolOutput.action_success(
            message=f"No pending reminder fires on {day}.",
            structured_data={"reminders": [], "on_day": day},
        )
    return UnifiedToolOutput.action_success(
        message=APIMessages.no_pending_reminders(locale),
        structured_data={"reminders": []},
    )


def _listing_summary(count: int, names: list[str], day: str | None) -> str:
    """The listing's message: technical English for the model (ADR-256), the day said."""
    on = f" on {day}" if day is not None else ""
    preview = ToolOutputMixin._build_item_preview(names, max_preview=5)
    return f"[{CONTEXT_DOMAIN_REMINDERS}] {count} reminder(s){on}: {preview}"


@read_tool(name="list_reminders", agent_name=AGENT_REMINDER)
@with_user_preferences
async def list_reminders_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    on_day: Annotated[str | None, ON_DAY_DESCRIPTION] = None,
    user_timezone: Annotated[str, InjectedToolArg] = DEFAULT_USER_DISPLAY_TIMEZONE,
    locale: Annotated[str | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """List pending reminders for the user.

    Returns the source-bounded compact pending page, soonest first, or every
    pending reminder that fires on one local day.
    Use get_lia_reminders_tool for management settings and pagination.

    Args:
        runtime: LangChain tool runtime.
        on_day: A date or an instant (ON_DAY_DESCRIPTION): only the reminders
            that fire on the user's local day of it.
        user_timezone: User timezone (injected by @with_user_preferences).
        locale: User language (injected by @with_user_preferences).

    Returns:
        UnifiedToolOutput with reminders list and formatted message
    """
    locale = resolve_language(locale)
    from src.domains.agents.application.authorization import load_actor
    from src.domains.agents.application.availability import require_application_tools
    from src.domains.reminders.service import ReminderService
    from src.infrastructure.database.session import get_db_context

    # Validate runtime config
    config = validate_runtime_config(runtime, "list_reminders_tool")
    if isinstance(config, UnifiedToolOutput):
        return config

    window = _requested_day(on_day, user_timezone)
    if isinstance(window, UnifiedToolOutput):
        return window
    day = window[0].date().isoformat() if window else None

    try:
        user_id = parse_user_id(config.user_id)

        async with get_db_context() as db:
            service = ReminderService(db)
            await require_application_tools(db)
            await load_actor(db, user_id)
            reminders = await service.list_pending_for_user(user_id, fires_between=window)
            await require_application_tools(db)
            await load_actor(db, user_id)

            if not reminders:
                return _nothing_pending(day, locale)

            # Build registry items for frontend rendering
            tz = ZoneInfo(user_timezone)
            registry_updates: dict[str, RegistryItem] = {}
            item_ids: list[str] = []
            item_names: list[str] = []

            for reminder in reminders:
                local_trigger = reminder.trigger_at.astimezone(tz)
                local_created = reminder.created_at.astimezone(tz)

                formatted_trigger = format_datetime_for_display(
                    local_trigger,
                    user_timezone=user_timezone,
                    locale=locale,
                )
                formatted_created = format_datetime_for_display(
                    local_created,
                    user_timezone=user_timezone,
                    locale=locale,
                )

                item_id = f"reminder_{reminder.id}"
                registry_updates[item_id] = RegistryItem(
                    id=item_id,
                    type=RegistryItemType.REMINDER,
                    payload={
                        "id": str(reminder.id),
                        "content": reminder.content,
                        "trigger_at": reminder.trigger_at.isoformat(),
                        "trigger_at_formatted": formatted_trigger,
                        "created_at": reminder.created_at.isoformat(),
                        "created_at_formatted": formatted_created,
                        **_reminder_schedule(reminder, locale),
                        "status": reminder.status,
                    },
                    meta=RegistryItemMeta(
                        source=CONTEXT_DOMAIN_REMINDERS,
                        domain=CONTEXT_DOMAIN_REMINDERS,
                        tool_name="list_reminders_tool",
                    ),
                )
                item_ids.append(item_id)
                item_names.append(reminder.content[:50] if reminder.content else item_id)

            summary = _listing_summary(len(reminders), item_names, day)

            logger.info(
                "list_reminders_tool_success",
                user_id=str(user_id),
                total=len(reminders),
            )

            return UnifiedToolOutput.data_success(
                message=summary,
                registry_updates=registry_updates,
                metadata={
                    "tool_name": "list_reminders_tool",
                    "total_results": len(reminders),
                },
            )

    except AuthorizationError as exc:
        from src.domains.agents.application.availability import application_access_error_code

        return UnifiedToolOutput.failure(
            message="Reminder access refused.", error_code=application_access_error_code(exc)
        )
    except SQLAlchemyError:
        return UnifiedToolOutput.failure(
            message="Reminder data unavailable.", error_code="DEPENDENCY_ERROR"
        )
    except Exception as e:
        logger.error(
            "list_reminders_tool_error",
            error=str(e),
            error_type=type(e).__name__,
            exc_info=True,
        )
        return UnifiedToolOutput.failure(
            message=APIMessages.reminder_list_error(str(e)),
            error_code="reminder_list_failed",
        )


@write_tool(name="cancel_reminder", agent_name=AGENT_REMINDER)
@with_user_preferences
async def cancel_reminder_tool(
    reminder_identifier: Annotated[
        str,
        "Reminder ID (UUID), or 'next' for the upcoming reminder",
    ],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    user_timezone: Annotated[str, InjectedToolArg] = DEFAULT_USER_DISPLAY_TIMEZONE,
    locale: Annotated[str | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Cancel a pending reminder (creates draft for user confirmation).

    Identifies the reminder, fetches its details, and creates a deletion
    draft that requires user confirmation via HITL before actual cancellation.

    Args:
        reminder_identifier: Reminder UUID or natural reference ('next', etc.)
        runtime: LangChain tool runtime.
        user_timezone: User timezone (injected by @with_user_preferences).
        locale: User language (injected by @with_user_preferences).

    Returns:
        UnifiedToolOutput with DRAFT RegistryItem (requires_confirmation=True)
    """
    locale = resolve_language(locale)
    from src.domains.agents.tools.application_reminder_tools import reminder_removal_proposal

    config = validate_runtime_config(runtime, "cancel_reminder_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    return await reminder_removal_proposal(
        parse_user_id(config.user_id), reminder_identifier, locale
    )


# =============================================================================
# Draft Executor (HITL callback)
# =============================================================================


async def execute_reminder_delete_draft(
    draft_content: dict[str, Any], user_id: UUID, deps: Any
) -> dict[str, Any]:
    """An old draft has no full source snapshot; require a new native confirmation."""
    return {"success": False, "error_code": "SCHEMA_CHANGED"}


# =============================================================================
# Tool Catalog Export
# =============================================================================

REMINDER_TOOLS = [
    create_reminder_tool,
    list_reminders_tool,
    cancel_reminder_tool,
]

__all__ = [
    "REMINDER_TOOLS",
    "cancel_reminder_tool",
    "create_reminder_tool",
    "execute_reminder_delete_draft",
    "list_reminders_tool",
]
