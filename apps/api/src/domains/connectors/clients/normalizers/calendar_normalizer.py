"""
Calendar normalizer: CalDAV VEVENT → dict format Google Calendar API.

Converts caldav Event objects to the dict structure
expected by calendar_tools.py (same format as GoogleCalendarClient).
"""

from contextlib import suppress
from datetime import date, datetime
from typing import Any

import structlog

from src.domains.connectors.clients.calendar_options import ical_options
from src.domains.connectors.clients.event_recurrence import SERIES_SCHEDULE_EDITABLE
from src.domains.connectors.clients.normalizers.calendar_occurrence import caldav_occurrence_fields

logger = structlog.get_logger(__name__)


def normalize_vevent(event: Any) -> dict[str, Any]:
    """
    Normalize a caldav Event to Google Calendar API dict format.

    Args:
        event: caldav Event object (with vobject_instance).

    Returns:
        Dict matching Google Calendar API event format.
    """
    vevent = event.vobject_instance.vevent

    result: dict[str, Any] = {}

    # ID — use UID from VEVENT
    result["id"] = _get_prop(vevent, "uid", str(event.url) if hasattr(event, "url") else "unknown")

    # Summary
    result["summary"] = _get_prop(vevent, "summary", "")

    # Start
    dtstart = _get_prop_value(vevent, "dtstart")
    if dtstart is not None:
        result["start"] = _format_datetime_field(dtstart)
    else:
        result["start"] = {}

    # End
    dtend = _get_prop_value(vevent, "dtend")
    if dtend is not None:
        result["end"] = _format_datetime_field(dtend)
    else:
        result["end"] = {}

    # Location
    location = _get_prop(vevent, "location")
    if location:
        result["location"] = location

    # Description
    description = _get_prop(vevent, "description")
    if description:
        result["description"] = description

    # Status
    status = _get_prop(vevent, "status")
    if status:
        result["status"] = status.lower()

    result.update(_people(vevent))
    result.update(ical_options(vevent))

    # Created / Updated
    created = _get_prop_value(vevent, "created")
    if created and isinstance(created, datetime):
        result["created"] = created.isoformat()

    updated = _get_prop_value(vevent, "last_modified")
    if updated and isinstance(updated, datetime):
        result["updated"] = updated.isoformat()

    # No web link for iCloud
    result["htmlLink"] = None
    result.update(
        caldav_occurrence_fields(
            uid=str(result["id"]),
            rule=_get_prop_value(vevent, "rrule"),
            original=_get_prop_value(vevent, "recurrence_id"),
            recurring_resource=_is_recurring_resource(event.vobject_instance, vevent),
        )
    )
    if _has_fixed_occurrences(event.vobject_instance, vevent):
        result[SERIES_SCHEDULE_EDITABLE] = False

    return result


def _is_recurring_resource(calendar: object, vevent: object) -> bool:
    """Preserve resource identity even when explanatory recurrence text cannot be served."""
    components = getattr(calendar, "vevent_list", [])
    if isinstance(components, list) and len(components) > 1:
        return True
    return any(
        hasattr(vevent, name) for name in ("rrule", "rdate", "exrule", "exdate", "recurrence_id")
    )


def _has_fixed_occurrences(calendar: object, vevent: object) -> bool:
    """A master-only update cannot move separately dated occurrences or exceptions."""
    components = getattr(calendar, "vevent_list", [])
    return (isinstance(components, list) and len(components) > 1) or any(
        hasattr(vevent, name) for name in ("rdate", "exdate", "exrule", "recurrence_id")
    )


def normalize_calendar(cal: Any, display_name: str | None) -> dict[str, Any]:
    """
    Normalize a caldav Calendar to Google Calendar API dict format.

    The display name is RESOLVED BY THE CALLER: on an async caldav client it is
    only reachable through ``await cal.get_display_name()`` (the deprecated
    ``name`` property returns that coroutine), and this normalizer is
    synchronous on purpose — reading the attribute here put a coroutine in
    ``summary`` (production, 2026-09-11).

    Args:
        cal: caldav Calendar object.
        display_name: The calendar's display name, or ``None`` when the server
            exposes none — the URL then stands in as the summary.

    Returns:
        Dict matching Google Calendar API calendar list item.
    """
    cal_id = str(cal.url) if hasattr(cal, "url") else "unknown"
    display_name = display_name or cal_id

    result: dict[str, Any] = {
        "id": cal_id,
        "summary": display_name,
        "primary": False,
    }

    # Try to extract timezone from calendar properties
    tz = getattr(cal, "get_supported_components", None)
    if tz:
        result["timeZone"] = "UTC"  # Default, CalDAV doesn't always expose TZ

    return result


def _format_datetime_field(value: Any) -> dict[str, Any]:
    """
    Format a dtstart/dtend value to Google Calendar API start/end format.

    Handles both date (all-day) and datetime (timed) events.
    """
    if isinstance(value, datetime):
        field: dict[str, Any] = {"dateTime": value.isoformat()}
        if value.tzinfo:
            field["timeZone"] = (
                getattr(value.tzinfo, "zone", None)
                or getattr(value.tzinfo, "key", None)
                or getattr(value.tzinfo, "_name", None)
                or str(value.tzinfo)
            )
        return field
    elif isinstance(value, date):
        return {"date": value.isoformat()}
    else:
        return {"dateTime": str(value)}


def _party(line: Any) -> dict[str, str]:
    """One ATTENDEE or ORGANIZER line as Google's ``{email, displayName}``."""
    value = str(line.value) if hasattr(line, "value") else str(line)
    party: dict[str, str] = {"email": value.replace("mailto:", "").replace("MAILTO:", "")}
    # Display name from CN parameter
    cn = getattr(line, "cn_paramval", None) or getattr(line, "CN_paramval", None)
    if cn:
        party["displayName"] = str(cn)
    return party


def _people(vevent: Any) -> dict[str, Any]:
    """The event's attendees and organiser, in Google's and Outlook's shape.

    The organiser is kept so « the meeting with Marc » finds an event Marc
    organised whatever the provider (ADR-367). Absent keys stay absent.
    """
    people: dict[str, Any] = {}
    attendees = _extract_attendees(vevent)
    if attendees:
        people["attendees"] = attendees
    organizer = getattr(vevent, "organizer", None)
    if organizer is not None:
        people["organizer"] = _party(organizer)
    return people


def _extract_attendees(vevent: Any) -> list[dict[str, str]]:
    """Extract attendees from VEVENT."""
    attendees = []
    attendee_list = getattr(vevent, "attendee_list", [])

    for attendee in attendee_list:
        attendee_dict = _party(attendee)

        # Response status from PARTSTAT parameter
        partstat = getattr(attendee, "partstat_paramval", None) or getattr(
            attendee, "PARTSTAT_paramval", None
        )
        if partstat:
            status_map = {
                "ACCEPTED": "accepted",
                "DECLINED": "declined",
                "TENTATIVE": "tentative",
                "NEEDS-ACTION": "needsAction",
            }
            attendee_dict["responseStatus"] = status_map.get(str(partstat).upper(), "needsAction")

        attendees.append(attendee_dict)

    return attendees


def _get_prop(vevent: Any, prop_name: str, default: str = "") -> str:
    """Safely get a string property from a VEVENT."""
    with suppress(Exception):
        prop = getattr(vevent, prop_name, None)
        if prop is not None:
            return str(prop.value) if hasattr(prop, "value") else str(prop)
    return default


def _get_prop_value(vevent: Any, prop_name: str) -> Any:
    """Safely get the raw value of a VEVENT property."""
    with suppress(Exception):
        prop = getattr(vevent, prop_name, None)
        if prop is not None:
            return prop.value
    return None
