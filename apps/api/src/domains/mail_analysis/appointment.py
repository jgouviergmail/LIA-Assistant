"""What the time a mail gives runs into: COMPUTED on the reader's wall, never a model's word.

Asked to say what a mail changes for the reader's calendar, two families wrote that a 10 o'clock
meeting collided with a 2 pm one, and another that an interview moved onto a weekly meeting
« collides with nothing » (the bench, 2026-11-23). A model answers the new start (the sort,
``event_start``); the overlap is arithmetic, on the wall times the records carry:

- a span is half-open: an event ending at the new start is not in its way;
- a day-long event carries no start, so it is never in the way;
- the event a mail MOVES — the ONE listed event that starts at the earlier time it gives —
  lends its length and is never in its own way; a day alone names no time, and two events
  starting then name none;
- a brief is told what the time runs into (:func:`overlapping`, marked on the records it reads);
  a collision is said of a change to the calendar it PROPOSES (:func:`collisions`), never of an
  event it deletes.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import date, datetime, timedelta

from src.core.constants import MAIL_ANALYSIS_DEFAULT_EVENT_MINUTES
from src.domains.mail_analysis.proposals import Proposal
from src.domains.mail_analysis.records import Record
from src.domains.mail_analysis.vocabulary import MailProposal

#: The proposals that put the appointment in the calendar (a new one, or a listed one moved).
_CALENDAR_CHANGES = frozenset({MailProposal.EVENT_CREATE, MailProposal.EVENT_UPDATE})


def _span(record: Record) -> tuple[datetime, datetime] | None:
    """The wall times an event holds; None for a task, a reminder or a day-long event."""
    if record.kind != "event" or record.start is None:
        return None
    end = record.end if record.end is not None and record.end > record.start else None
    return record.start, end or record.start + timedelta(
        minutes=MAIL_ANALYSIS_DEFAULT_EVENT_MINUTES
    )


def moved_event(records: Sequence[Record], was: datetime | date | None) -> Record | None:
    """The ONE listed event that starts at ``was``; None for a day alone, none or several."""
    if not isinstance(was, datetime):
        return None
    found = [record for record in records if (span := _span(record)) and span[0] == was]
    return found[0] if len(found) == 1 else None


def _runs_into(
    start: datetime, records: Sequence[Record], moved: Record | None, gone: Collection[Record]
) -> tuple[Record, ...]:
    """The listed events ``start`` runs into, the moved and the deleted ones apart."""
    own = _span(moved) if moved is not None else None
    length = own[1] - own[0] if own else timedelta(minutes=MAIL_ANALYSIS_DEFAULT_EVENT_MINUTES)
    end = start + length
    return tuple(
        record
        for record in records
        if record is not moved
        and record not in gone
        and (span := _span(record)) is not None
        and span[0] < end
        and start < span[1]
    )


def overlapping(
    start: datetime | None, records: Sequence[Record], *, was: datetime | date | None = None
) -> tuple[Record, ...]:
    """The listed events the time a mail gives runs into — what a brief is SHOWN, marked.

    Args:
        start: The new start the sort read in the mail, on the reader's wall, or None.
        records: The reader's records of the days concerned.
        was: The earlier start the sort read: the event starting then is the one moved.

    Returns:
        The events in its way, in the order listed.
    """
    if start is None:
        return ()
    return _runs_into(start, records, moved_event(records, was), ())


def collisions(
    proposals: Sequence[Proposal],
    start: datetime | None,
    records: Sequence[Record],
    *,
    was: datetime | date | None = None,
) -> tuple[Record, ...]:
    """The listed events an appointment a brief PROPOSES to put at ``start`` would overlap.

    Args:
        proposals: The proposals kept: only a calendar change collides.
        start: The new start the sort read, or None.
        records: The records the brief was shown.
        was: The earlier start the sort read: where no proposal names the event moved, the one
            starting then is it.

    Returns:
        The events overlapped, the moved and the deleted ones apart.
    """
    if start is None or not any(proposal.kind in _CALENDAR_CHANGES for proposal in proposals):
        return ()
    updated = next(
        (p.record for p in proposals if p.kind is MailProposal.EVENT_UPDATE and p.record), None
    )
    gone = [p.record for p in proposals if p.kind is MailProposal.EVENT_DELETE and p.record]
    return _runs_into(start, records, updated or moved_event(records, was), gone)


__all__ = ["collisions", "moved_event", "overlapping"]
