"""The context a brief reads, as its prompt states it: each section, or why it holds nothing.

- The RECORDS shown: the events of the appointment's days that matter — every event in its way
  and the one it moves, always; the others soonest first, under the bound —, then the tasks and
  the reminders, numbered per kind (``records.numbered``). What the time runs into is computed
  on every event read (``appointment``) and MARKED: a model compares no time.
- Every section says what it holds, or why it holds nothing (ADR-292): « could not be read » and
  « nothing is connected » are never « none », which a brief reads as a free afternoon; a day
  read in part is never said free.
- What the sender, the conversation and the records say is external content a model never
  obeys; the words around them come from the prompt store (``mail_analysis_lines``).
"""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from datetime import date, datetime

from src.core.constants import MAIL_ANALYSIS_RECORDS_PER_KIND_MAX
from src.core.external_content import wrap_external_content
from src.domains.mail_analysis.appointment import moved_event, overlapping
from src.domains.mail_analysis.context import MailContext
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.mail_block import conversation_block, lines
from src.domains.mail_analysis.proposals import item_refs
from src.domains.mail_analysis.records import Record, numbered
from src.domains.mail_analysis.sender import SenderContext
from src.domains.mail_analysis.sort import SortedMail
from src.domains.mail_analysis.sources import Section

_STAMP = "%Y-%m-%d %H:%M"


def shown_records(context: MailContext, sorted_mail: SortedMail) -> tuple[Record, ...]:
    """The records a brief is shown, numbered: the events that matter, the tasks, the reminders.

    Args:
        context: What was read around the mail.
        sorted_mail: Its sort (the appointment it sets or moves).

    Returns:
        The records, events in the day's order first.
    """
    events = context.events.items
    start, was = sorted_mail.event_start, sorted_mail.event_was
    moved = moved_event(events, was)
    kept = set(overlapping(start, events, was=was)) | ({moved} if moved else set())
    for record in events:
        if len(kept) >= MAIL_ANALYSIS_RECORDS_PER_KIND_MAX:
            break
        kept.add(record)
    shown = [record for record in events if record in kept]
    return numbered([*shown, *context.tasks.items, *context.reminders.items])


def _wrapped(text: str, source: str, kind: str) -> str:
    return wrap_external_content(text, source_url=source, source_type=kind)


def sender_block(known: SenderContext) -> str:
    """What is known of the sender, or why nothing is."""
    words = lines()
    if known.status == "disabled":
        return words["no_address_book"]
    if known.status == "unavailable":
        return words["not_read"]
    if known.sender.kind == "name_only":
        return words["name_only"].format(name=known.sender.name)
    if known.status == "empty" or known.payload is None:
        return words["nothing_on_record"]
    payload = json.dumps(known.payload, ensure_ascii=False, separators=(",", ":"), default=str)
    return _wrapped(payload, "sender", "record")


def thread_block(thread: Section[str]) -> str:
    """The earlier messages of the conversation, or why there are none."""
    words = lines()
    if thread.status == "unavailable":
        return words["not_read"]
    if thread.status != "used":
        return words["none"]
    return conversation_block(thread)


def _record_line(record: Record, marked: Collection[Record]) -> str:
    line = " | ".join(part for part in (record.when, record.title, record.who) if part)
    # The reference closes the line, in brackets: a handle to answer with, not a name a
    # summary quotes (measured 2026-11-23: leading the line, it was written in one in four).
    line += f" [{record.ref}]"
    return f"{line} {lines()['overlap_mark']}" if record in marked else line


def _state(section: Section[Record], source_key: str) -> str | None:
    """Why a source of records holds less than everything: unread, unconnected, cut."""
    words = lines()
    source = words[source_key]
    if section.status == "unavailable":
        return words["source_not_read"].format(source=source)
    if section.status == "disabled":
        return words["source_not_connected"].format(source=source)
    return words["source_more"].format(source=source) if section.cut else None


def records_block(
    records: Sequence[Record], context: MailContext, *, days_read: bool, marked: Collection[Record]
) -> str:
    """The reader's records the mail may concern, the overlaps marked, the gaps said.

    Args:
        records: The records shown (:func:`shown_records`).
        context: What was read around the mail.
        days_read: An appointment's days were asked of the calendar.
        marked: The records the appointment's time runs into.

    Returns:
        The block.
    """
    sources: list[tuple[Section[Record], str]] = (
        [(context.events, "source_events")] if days_read else []
    )
    sources += [(context.tasks, "source_tasks"), (context.reminders, "source_reminders")]
    states = [state for section, key in sources if (state := _state(section, key))]
    listed = [_record_line(record, marked) for record in records]
    if not listed and not states:
        return lines()["none"]
    block = [_wrapped("\n".join(listed), "records", "record")] if listed else []
    return "\n".join([*block, *states])


def _moment(moment: datetime | date) -> str:
    return moment.strftime(_STAMP) if isinstance(moment, datetime) else moment.isoformat()


def appointment_line(
    sorted_mail: SortedMail, events: Section[Record], marked: Collection[Record]
) -> str:
    """The appointment the mail sets or moves, and what its time runs into — computed.

    Args:
        sorted_mail: The sort (its start and earlier start).
        events: The events of its days, as read.
        marked: The events its time runs into.

    Returns:
        The line.
    """
    words = lines()
    start, day, was = sorted_mail.event_start, sorted_mail.event_on, sorted_mail.event_was
    if day is None and was is None:
        return words["appointment_none"]
    earlier = f" {words['appointment_earlier'].format(was=_moment(was))}" if was else ""
    if day is None:
        return words["appointment_cancelled"].format(earlier=earlier)
    if start is None:
        return words["appointment_day"].format(day=day.isoformat(), earlier=earlier)
    if events.status in ("unavailable", "disabled"):
        key = "appointment_unread"
    elif marked:
        key = "appointment_marked"
    else:
        # A day read in part is never said free: an event past the cut may be in the way.
        key = "appointment_partial" if events.cut else "appointment_free"
    return words[key].format(start=_moment(start), earlier=earlier)


def items_block(items: Sequence[MailItem]) -> str:
    """What the mail brings, as the sort read it — numbered ``I1``… for the brief's actions,
    wrapped as the external content it was read from."""
    words = lines()
    if not items:
        return words["items_none"]
    listed = []
    for ref, item in item_refs(items).items():
        details = ""
        if item.day is not None and item.at is not None:
            details += words["item_at"].format(
                day=item.day.isoformat(), time=item.at.strftime("%H:%M")
            )
        elif item.day is not None:
            details += words["item_on"].format(day=item.day.isoformat())
        if item.place:
            details += words["item_place"].format(place=item.place)
        if item.person:
            details += words["item_person"].format(person=item.person)
        listed.append(
            words["item_line"].format(
                ref=ref, kind=item.kind.value, title=item.title, details=details
            )
        )
    return _wrapped("\n".join(listed), "items", "item")


__all__ = [
    "appointment_line",
    "items_block",
    "records_block",
    "sender_block",
    "shown_records",
    "thread_block",
]
