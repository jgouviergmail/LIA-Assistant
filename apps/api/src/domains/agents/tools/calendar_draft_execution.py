"""Calendar draft execution callbacks (HITL confirm path).

Extracted from calendar_tools (2026-08, file-size ratchet): the functions the
draft-executor registry invokes when the user confirms an event draft. They
resolve the provider client for the "calendar" category. Updates and deletions
require the captured preview source and calendar; creations keep their captured destination.
"""

from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.i18n_api_messages import APIMessages
from src.domains.agents.calendar.answer_manifest import EVENT_ANSWERS
from src.domains.agents.calendar.event_options import event_options
from src.domains.agents.draft_source import (
    SourceTargetChangedError,
    confirmed_source_destination,
    confirmed_source_target,
    require_source_record,
)
from src.domains.agents.effects.scope import current_scope
from src.domains.agents.tools.common import ToolErrorCode, ToolErrorModel
from src.domains.connectors.clients.calendar_targets import (
    is_concrete_calendar_target,
    require_safe_event_target,
)
from src.domains.connectors.clients.event_bounds import (
    BoundsChange,
    bounds_of,
    change_of,
    series_bounds,
)
from src.domains.connectors.clients.event_recurrence import (
    RecurrenceNotHeldError,
    first_day_of,
    require_safe_series_edit,
)
from src.domains.connectors.clients.lifetime import owned_client
from src.domains.connectors.clients.protocols import CalendarClientProtocol
from src.domains.connectors.models import ConnectorType

logger = structlog.get_logger(__name__)


async def execute_event_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """
    Execute an event draft: actually create the calendar event.

    Called by the draft executor (``services/draft_executor.py``) once the person confirms.

    Args:
        draft_content: Dict with event content from draft
        user_id: User UUID
        deps: ToolDependencies for getting Google Calendar client

    Returns:
        Dict with create result

    Raises:
        Exception: If event creation fails
    """
    from src.domains.connectors.provider_resolver import resolve_client_for_category

    client, resolved_type = await resolve_client_for_category("calendar", user_id, deps)
    async with owned_client(client):
        destination = confirmed_source_destination(
            draft_content, client, resolved_type, container_id=draft_content.get("calendar_id")
        )
        if not is_concrete_calendar_target(resolved_type, destination.container_id):
            raise SourceTargetChangedError("The preview did not identify a calendar.")
        assert destination.container_id is not None
        calendar_id = destination.container_id
        # The effect's key names this act, so a resend inside the client is the same act (S1).
        scope = current_scope()

        # Typed as the calendars' contract: bounds, never text (ADR-380).
        calendar: CalendarClientProtocol = client
        result = await calendar.create_event(
            summary=draft_content["summary"],
            bounds=bounds_of(
                draft_content["start_datetime"],
                draft_content["end_datetime"],
                _zone(draft_content),
                all_day=bool(draft_content.get("all_day", False)),
            ),
            description=draft_content.get("description"),
            location=draft_content.get("location"),
            attendees=draft_content.get("attendees"),
            calendar_id=calendar_id,
            add_conference=draft_content.get("add_conference", False),
            idempotency_key=scope.idempotency_key if scope is not None else None,
            options=event_options(draft_content),
        )

        # No PII at INFO: the event title is user content (ids and flags only).
        logger.info(
            "event_draft_executed",
            user_id=str(user_id),
            event_id=result.get("id"),
            calendar_id=calendar_id,
            has_conference_link=bool(extract_conference_link(result)),
        )

        response: dict[str, Any] = {
            "success": True,
            "event_id": result.get("id"),
            "html_link": result.get("htmlLink"),
            "summary": draft_content["summary"],
            "start": draft_content["start_datetime"],
            "end": draft_content["end_datetime"],
            "calendar_id": calendar_id,
            "message": APIMessages.event_created_successfully(draft_content["summary"]),
        }
        # Only claim a conference link the provider actually returned: Meet/Teams
        # creation is best-effort and can fail while the event itself succeeds.
        conference_link = extract_conference_link(result)
        if conference_link:
            response["conference_link"] = conference_link
        return response


def extract_conference_link(event: dict[str, Any]) -> str | None:
    """Extract the video join URL from a created event, if any.

    ``hangoutLink`` is Google's convenience field; the video entry point of
    ``conferenceData`` is the canonical cross-provider source (the Graph
    normalizer produces the same shape for Teams).
    """
    if event.get("hangoutLink"):
        return str(event["hangoutLink"])
    entry_points = (event.get("conferenceData") or {}).get("entryPoints", [])
    return next(
        (
            str(ep["uri"])
            for ep in entry_points
            if ep.get("entryPointType") == "video" and ep.get("uri")
        ),
        None,
    )


def _zone(draft_content: dict[str, Any]) -> ZoneInfo:
    """The zone a draft's times were written in: the person's."""
    return ZoneInfo(draft_content.get("timezone") or DEFAULT_USER_DISPLAY_TIMEZONE)


async def _reached(
    client: CalendarClientProtocol,
    draft_content: dict[str, Any],
    calendar_id: str,
    provider: ConnectorType,
) -> tuple[str, dict[str, Any] | None]:
    """What an act reaches: this event, or the whole series it belongs to.

    Args:
        client: The calendar client.
        draft_content: The draft.
        calendar_id: The event's calendar.
        provider: The account's resolved provider.

    Returns:
        The event to act on, and the series' own event when the act reaches a series.
    """
    event_id: str = draft_content["event_id"]
    occurrence = await client.get_event(event_id, calendar_id)
    require_source_record(occurrence, "id", event_id)
    require_safe_event_target(provider, occurrence, draft_content.get("scope"))
    if draft_content.get("scope") != "series":
        return event_id, None
    series_id = occurrence.get("recurringEventId") or event_id
    master = occurrence if series_id == event_id else await client.get_event(series_id, calendar_id)
    require_source_record(master, "id", series_id)
    return series_id, master


def _new_bounds(
    draft_content: dict[str, Any], master: dict[str, Any] | None
) -> BoundsChange | None:
    """What a confirmed change says of the event's bounds (``event_bounds``, ADR-380).

    Args:
        draft_content: The draft.
        master: The series' own event when the change reaches a whole series.

    Returns:
        An event's own bounds as the draft gives them; a series' from its first
        day, and only when a move was asked; None when no bound changes.
    """
    zone = _zone(draft_content)
    start, end = draft_content.get("start_datetime"), draft_content.get("end_datetime")
    if master is None:
        return change_of(start, end, zone, all_day=draft_content.get("all_day"))
    first_day = first_day_of(master, zone.key)
    if not draft_content.get("moves_series") or not start or not end or first_day is None:
        # What was not asked is not sent: a provider resets a series' exceptions on a new start.
        return None
    all_day = bool(draft_content.get("all_day")) or "T" not in start
    return series_bounds(first_day, bounds_of(start, end, zone, all_day=all_day))


async def execute_event_update_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """
    Execute an event update draft: actually update the calendar event.

    Called by the draft executor (``services/draft_executor.py``) once the person confirms.

    Args:
        draft_content: Dict with update content from draft
        user_id: User UUID
        deps: ToolDependencies for getting Google Calendar client

    Returns:
        Dict with update result

    Raises:
        Exception: If event update fails
    """
    from src.domains.connectors.provider_resolver import resolve_client_for_category

    client, resolved_type = await resolve_client_for_category("calendar", user_id, deps)
    async with owned_client(client):
        try:
            target = confirmed_source_target(
                draft_content,
                client,
                resolved_type,
                item_id=draft_content.get("event_id"),
                container_id=draft_content.get("calendar_id"),
            )
            if not is_concrete_calendar_target(resolved_type, target.container_id):
                raise SourceTargetChangedError("The preview did not identify a calendar.")
            assert target.container_id is not None
            calendar_id = target.container_id
            event_id, master = await _reached(client, draft_content, calendar_id, resolved_type)
            if master is not None:
                require_safe_series_edit(
                    master,
                    changes_schedule=bool(
                        draft_content.get("moves_series") or draft_content.get("recurrence")
                    ),
                )
        except SourceTargetChangedError as error:
            return ToolErrorModel(code=ToolErrorCode.STALE_STATE, message=str(error)).to_response()
        except RecurrenceNotHeldError as error:
            return ToolErrorModel(
                code=ToolErrorCode.INVALID_INPUT, message=str(error)
            ).to_response()
        # Typed as the calendars' contract: bounds, never text (ADR-380).
        calendar: CalendarClientProtocol = client
        result = await calendar.update_event(
            event_id=event_id,
            summary=draft_content.get("summary"),
            bounds=_new_bounds(draft_content, master),
            description=draft_content.get("description"),
            location=draft_content.get("location"),
            attendees=draft_content.get("attendees"),
            calendar_id=calendar_id,
            # The attendees are told, as a deletion tells them and as Graph always does (D2).
            send_updates=draft_content.get("send_updates", "all"),
            add_conference=bool(draft_content.get("add_conference")),
            options=event_options(draft_content),
        )

        # No PII at INFO: the event title is user content (ids only).
        logger.info(
            "event_update_draft_executed",
            user_id=str(user_id),
            event_id=draft_content["event_id"],
            calendar_id=calendar_id,
        )

        response: dict[str, Any] = {
            "success": True,
            "event_id": result.get("id"),
            "html_link": result.get("htmlLink"),
            "summary": result.get("summary"),
            "calendar_id": calendar_id,
            "message": APIMessages.event_updated_successfully(result.get("summary", "")),
        }
        # As on creation: only a link the provider returned is claimed.
        conference_link = extract_conference_link(result)
        if conference_link:
            response["conference_link"] = conference_link
        return response


async def execute_event_answer_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """Give the answer the person confirmed, from the calendar the card read; the organiser is told.

    Args:
        draft_content: The card's content.
        user_id: The draft's owner.
        deps: ToolDependencies for getting the client.

    Returns:
        The answer given.

    Raises:
        ValueError: The card holds no answer a calendar knows: nothing leaves.
    """
    from src.domains.connectors.provider_resolver import resolve_client_for_category

    response = draft_content.get("response")
    if response not in EVENT_ANSWERS:
        raise ValueError("The card holds no answer a calendar knows.")
    client, resolved_type = await resolve_client_for_category("calendar", user_id, deps)
    async with owned_client(client):
        target = confirmed_source_target(
            draft_content,
            client,
            resolved_type,
            item_id=draft_content.get("event_id"),
            container_id=draft_content.get("calendar_id"),
        )
        if not is_concrete_calendar_target(resolved_type, target.container_id):
            raise SourceTargetChangedError("The preview did not identify a calendar.")
        assert target.container_id is not None
        event_id = target.item_id
        await client.respond_to_event(
            event_id,
            response,
            target.container_id,
            comment=draft_content.get("comment"),
        )
        logger.info("event_answer_draft_executed", user_id=str(user_id), event_id=event_id)
        return {"success": True, "event_id": event_id, "response": response}


async def execute_event_delete_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """
    Execute an event delete draft: actually delete the calendar event.

    Called by the draft executor (``services/draft_executor.py``) once the person confirms.

    Args:
        draft_content: Dict with delete content from draft
        user_id: User UUID
        deps: ToolDependencies for getting Google Calendar client

    Returns:
        Dict with delete result

    Raises:
        Exception: If event deletion fails
    """
    from src.domains.connectors.provider_resolver import resolve_client_for_category

    client, resolved_type = await resolve_client_for_category("calendar", user_id, deps)
    async with owned_client(client):
        try:
            target = confirmed_source_target(
                draft_content,
                client,
                resolved_type,
                item_id=draft_content.get("event_id"),
                container_id=draft_content.get("calendar_id"),
            )
            if not is_concrete_calendar_target(resolved_type, target.container_id):
                raise SourceTargetChangedError("The preview did not identify a calendar.")
            assert target.container_id is not None
            calendar_id = target.container_id
            event_id, _ = await _reached(client, draft_content, calendar_id, resolved_type)
        except SourceTargetChangedError as error:
            return ToolErrorModel(code=ToolErrorCode.STALE_STATE, message=str(error)).to_response()
        except RecurrenceNotHeldError as error:
            return ToolErrorModel(
                code=ToolErrorCode.INVALID_INPUT, message=str(error)
            ).to_response()
        await client.delete_event(
            event_id=event_id,
            send_updates=draft_content.get("send_updates", "all"),
            calendar_id=calendar_id,
        )

        # Extract summary from event data for message
        event_data = draft_content.get("current_event", {})
        summary = event_data.get("summary", "")

        # No PII at INFO: the event title is user content (ids only).
        logger.info(
            "event_delete_draft_executed",
            user_id=str(user_id),
            event_id=draft_content["event_id"],
            calendar_id=calendar_id,
        )

        return {
            "success": True,
            "event_id": draft_content["event_id"],
            "summary": summary,
            "message": APIMessages.event_deleted_successfully(draft_content["event_id"]),
        }
