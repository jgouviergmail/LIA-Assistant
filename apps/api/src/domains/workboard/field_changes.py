"""What an update does to a ticket's own fields: the row, and the history entry it owes (ADR-276).

Five groups of fields, each a pure function over the row being edited: it
applies the change, refuses what the caller may not touch, and answers the
history entry to write — or None when nothing changed. WRITING that entry stays
the service's: it knows who acted, and under which kind they sign.

Beside the service rather than inside it: the service file sits under the
logical-SLOC cap, and nothing here needs a session.

The rights are the board's oldest ones:

- **the words are the owner's** — the title, the description, the contract. A
  holder editing them is refused, whoever the holder is;
- **how LIA works the ticket is the owner's too** — the mode, and whether a
  kept contract closes it: LIA runs on the owner's account;
- **the priority and the dates are the work's**: whoever holds the ticket sets
  them;
- **the follow flag is the CALLER's own**, never the other side's.
"""

from __future__ import annotations

from src.core.exceptions import raise_invalid_input
from src.domains.workboard.constants import TicketEventKind, WorkboardError
from src.domains.workboard.field_rules import (
    check_dates,
    clean_description,
    clean_done_when,
    clean_title,
    valid_priority,
)
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.schemas import TicketUpdate

#: A history entry a change owes: its kind, and what it records.
Change = tuple[TicketEventKind, dict[str, object]]


def set_words(ticket: WorkboardTicket, data: TicketUpdate, *, is_owner: bool) -> None:
    """Set the title, the description and the contract — the owner's words, theirs alone.

    A contract rewritten is a contract nobody has checked: the last verdict
    goes with the words it judged (lot 29b). No history entry: the words are
    read on the ticket itself.

    Args:
        ticket: The row being edited.
        data: The request.
        is_owner: Whether the caller owns the ticket.

    Raises:
        ValidationError: A holder editing them, or a bound.
    """
    if data.title is None and data.description is None and data.done_when is None:
        return
    if not is_owner:
        raise_invalid_input(WorkboardError.PEER_CANNOT_EDIT_FIELD.value)
    if data.title is not None:
        ticket.title = clean_title(data.title)
    if data.description is not None:
        ticket.description = clean_description(data.description)
    done_when = clean_done_when(data.done_when)
    if data.done_when is not None and done_when != ticket.done_when:
        ticket.done_when, ticket.contract_verdict = done_when, None


def set_run_choices(ticket: WorkboardTicket, data: TicketUpdate, *, is_owner: bool) -> None:
    """Set how LIA works the ticket: its mode, and whether a kept contract closes it.

    Both are the OWNER's to set — LIA runs on their account, and a holder
    choosing the loop would be spending somebody else's quota. A holder's
    value is left unread rather than refused. No history entry: neither
    changes anything about the work, only how the next run is driven, and a
    line per toggle would bury the ones that matter (Q3).

    Args:
        ticket: The row being edited.
        data: The request.
        is_owner: Whether the caller owns the ticket.
    """
    if not is_owner:
        return
    if data.execution_mode is not None:
        ticket.execution_mode = data.execution_mode
    if data.close_when_met is not None:
        ticket.close_when_met = data.close_when_met


def set_priority(ticket: WorkboardTicket, data: TicketUpdate) -> Change | None:
    """Change the priority.

    Args:
        ticket: The row being edited.
        data: The request.

    Returns:
        The move to record, or None when the request leaves it as it is.

    Raises:
        ValidationError: A level the board does not have.
    """
    if data.priority is None or data.priority == ticket.priority:
        return None
    previous = ticket.priority
    ticket.priority = valid_priority(data.priority)
    return TicketEventKind.PRIORITY_CHANGED, {"from": previous, "to": ticket.priority}


def set_dates(ticket: WorkboardTicket, data: TicketUpdate) -> Change | None:
    """Set or clear the two dates, validating the pair that results.

    The history is read to understand what happened, so the entry carries the
    two values rather than the bare fact that something moved. ISO strings:
    the reader's own timezone is applied where it is DISPLAYED, never frozen
    into the log.

    Args:
        ticket: The row being edited.
        data: The request.

    Returns:
        The change to record, or None when both dates stay as they are.

    Raises:
        ValidationError: When the resulting pair is inverted.
    """
    start_at = None if data.clear_start_at else (data.start_at or ticket.start_at)
    due_at = None if data.clear_due_at else (data.due_at or ticket.due_at)
    if (start_at, due_at) == (ticket.start_at, ticket.due_at):
        return None
    check_dates(start_at, due_at)
    previous_start, previous_due = ticket.start_at, ticket.due_at
    ticket.start_at, ticket.due_at = start_at, due_at
    return TicketEventKind.DATES_CHANGED, {
        "from_start": previous_start.isoformat() if previous_start else None,
        "to_start": start_at.isoformat() if start_at else None,
        "from_due": previous_due.isoformat() if previous_due else None,
        "to_due": due_at.isoformat() if due_at else None,
    }


def set_follow(ticket: WorkboardTicket, data: TicketUpdate, *, is_owner: bool) -> Change | None:
    """Set the CALLER's own follow flag, never the other side's.

    The owner's is ``follow_owner``; the holder's — a connected person, or the
    administration, which has one flag for all its administrators — is
    ``follow_assignee``.

    Args:
        ticket: The row being edited.
        data: The request.
        is_owner: Whether the caller owns the ticket.

    Returns:
        The switch to record, or None when the request does not name it.
    """
    if data.follow is None:
        return None
    if is_owner:
        ticket.follow_owner = data.follow
    else:
        ticket.follow_assignee = data.follow
    return TicketEventKind.FOLLOW_CHANGED, {"to": data.follow}


__all__ = [
    "Change",
    "set_dates",
    "set_follow",
    "set_priority",
    "set_run_choices",
    "set_words",
]
