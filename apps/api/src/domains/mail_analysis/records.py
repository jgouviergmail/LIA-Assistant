"""The reader's own records a mail may concern, as a brief reads them: on their wall, numbered.

Three kinds, one line each: an EVENT of the days an appointment the mail sets or moves falls on,
a TASK due in the window, a REMINDER that rings in it. Pure: what the readers read
(``mail_analysis.context``) comes in, the records come out.

- A time is read on the READER's wall, whatever zone the provider wrote it in (Google with an
  offset, Graph without one beside the zone it names, ``workbench.calendar_times``): a brief
  compares nothing a model computed — the overlaps are counted on these wall times (the bench,
  third round).
- A day-long event is a day: it carries no start, so nothing is ever « in its way ».
- People are named by their names, never by an address, and the reader is not one of them.
- A model answers with a record's REFERENCE (``E1``, ``T2``, ``R1``), numbered per kind in the
  order read; what a gesture opens (the event in its calendar, the task in its list, the
  reminder) travels beside it, never shown to a model.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any, Final, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from src.core.constants import MAIL_ANALYSIS_RECORD_PEOPLE_MAX, MAIL_ANALYSIS_RECORD_TITLE_MAX_CHARS
from src.core.field_names import FIELD_TASK_LIST_ID
from src.core.task_due import task_due_day
from src.domains.mail_analysis.rules import trim_words
from src.domains.workbench.calendar_times import provider_time

RecordKind = Literal["event", "task", "reminder"]

#: The letter a kind's references start with, as the brief's prompt lists them.
_PREFIXES: Final[dict[RecordKind, str]] = {"event": "E", "task": "T", "reminder": "R"}
_MINUTE: Final = "%H:%M"


@dataclass(frozen=True, slots=True)
class Record:
    """One record of the reader's a mail may concern.

    Attributes:
        kind: An event, a task or a reminder.
        when: Its time as a model reads it, on the reader's wall.
        title: Its title, trimmed.
        who: The people it names, by name.
        start: When it starts on the reader's wall (an event's, a reminder's), None for a task
            and a day-long event.
        end: When an event ends there.
        target: What a gesture opens: the event's, the task's or the reminder's id.
        container: Where it lives: the event's calendar, the task's list.
        ref: The reference a model answers with (``numbered``).
    """

    kind: RecordKind
    when: str
    title: str
    who: str = ""
    start: datetime | None = None
    end: datetime | None = None
    target: str = ""
    container: str = ""
    ref: str = ""


def _wall(edge: object, zone: ZoneInfo) -> tuple[bool, datetime | date] | None:
    """An event's start or end on the reader's wall: ``(all_day, day or wall time)``."""
    read = provider_time(edge) if isinstance(edge, Mapping) else None
    if read is None:
        return None
    all_day, value = read
    if all_day:
        return True, date.fromisoformat(value)
    instant = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(zone)
    return False, instant.replace(tzinfo=None)


def _people(event: Mapping[str, Any]) -> str:
    """The people an event names, by name, the reader apart."""
    names: list[str] = []
    for attendee in event.get("attendees") or []:
        if not isinstance(attendee, Mapping) or attendee.get("self"):
            continue
        name = " ".join(str(attendee.get("displayName") or "").split())
        if name and name not in names:
            names.append(name)
    return ", ".join(names[:MAIL_ANALYSIS_RECORD_PEOPLE_MAX])


def _title(value: object) -> str:
    return trim_words(str(value or ""), MAIL_ANALYSIS_RECORD_TITLE_MAX_CHARS)


def event_record(
    event: Mapping[str, Any], zone: ZoneInfo, *, calendar_id: str = ""
) -> Record | None:
    """An event of the reader's calendar, on their wall; None when its time cannot be read.

    Args:
        event: The event, as a calendar client normalises it.
        zone: The reader's zone.
        calendar_id: The calendar it was read in.

    Returns:
        The record, or None.
    """
    start, end = _wall(event.get("start"), zone), _wall(event.get("end"), zone)
    if start is None:
        return None
    first = start[1]
    begins = first if not start[0] and isinstance(first, datetime) else None
    last = end[1] if end is not None and not end[0] else None
    ends = last if begins and isinstance(last, datetime) and last > begins else None
    return Record(
        kind="event",
        when=_event_when(first, begins, ends),
        title=_title(event.get("summary")),
        who=_people(event),
        start=begins,
        end=ends,
        target=str(event.get("id") or ""),
        container=calendar_id,
    )


def _event_when(first: datetime | date, begins: datetime | None, ends: datetime | None) -> str:
    """An event's time as a model reads it: a day, a span within a day, or across days."""
    if begins is None:
        return f"{first.isoformat()[:10]}, all day"
    stamp = f"%Y-%m-%d {_MINUTE}"
    if ends is None:
        return begins.strftime(stamp)
    if ends.date() == begins.date():
        return f"{begins.strftime(stamp)}–{ends.strftime(_MINUTE)}"
    return f"{begins.strftime(stamp)} – {ends.strftime(stamp)}"


def task_record(task: Mapping[str, Any], zone: ZoneInfo) -> Record | None:
    """An open task of the reader's, with its due day; None without a title.

    Args:
        task: The task, as the tasks clients answer it (its list's id beside it).
        zone: The reader's zone, which a To Do due is read in.

    Returns:
        The record, or None.
    """
    title = _title(task.get("title"))
    if not title:
        return None
    day = task_due_day(task, zone)
    return Record(
        kind="task",
        when=f"due {day.isoformat()}" if day is not None else "no due date",
        title=title,
        target=str(task.get("id") or ""),
        container=str(task.get(FIELD_TASK_LIST_ID) or ""),
    )


def reminder_record(
    reminder_id: UUID, content: str, trigger_at: datetime, zone: ZoneInfo
) -> Record:
    """A reminder of the reader's, at its time on their wall.

    Args:
        reminder_id: The reminder.
        content: What it says.
        trigger_at: When it rings, an instant.
        zone: The reader's zone.

    Returns:
        The record.
    """
    instant = trigger_at if trigger_at.tzinfo is not None else trigger_at.replace(tzinfo=UTC)
    rings = instant.astimezone(zone).replace(tzinfo=None)
    return Record(
        kind="reminder",
        when=rings.strftime(f"%Y-%m-%d {_MINUTE}"),
        title=_title(content),
        start=rings,
        target=str(reminder_id),
    )


def numbered(records: Sequence[Record]) -> tuple[Record, ...]:
    """The records with the references a model answers with: per kind, in the order given."""
    counts: dict[RecordKind, int] = {}
    kept: list[Record] = []
    for record in records:
        counts[record.kind] = counts.get(record.kind, 0) + 1
        kept.append(replace(record, ref=f"{_PREFIXES[record.kind]}{counts[record.kind]}"))
    return tuple(kept)


__all__ = [
    "Record",
    "RecordKind",
    "event_record",
    "numbered",
    "reminder_record",
    "task_record",
]
