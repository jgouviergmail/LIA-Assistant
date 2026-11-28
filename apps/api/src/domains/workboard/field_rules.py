"""The bounds a ticket's own fields obey, checked at every write (ADR-276).

Pure: each rule reads a value and its published setting, and refuses with the
board's stable code (:class:`WorkboardError`), never a sentence. The service
applies them to a creation and to an edit alike, so a field has ONE rule
whichever door writes it, and the bounds are the ones the board publishes
(ADR-184).
"""

from __future__ import annotations

from datetime import datetime

from src.core.config import settings
from src.core.exceptions import raise_invalid_input
from src.domains.workboard.constants import TicketPriority, TicketStatus, WorkboardError
from src.domains.workboard.contract import criteria_of

_STATUSES = frozenset(status.value for status in TicketStatus)
_PRIORITIES = frozenset(priority.value for priority in TicketPriority)


def clean_title(title: str) -> str:
    """Validate a title against the published bound.

    Args:
        title: What the caller sent.

    Returns:
        The trimmed title.

    Raises:
        ValidationError: Blank, or longer than ``workboard_title_max_chars``.
    """
    cleaned = title.strip()
    if not cleaned:
        raise_invalid_input(WorkboardError.TITLE_REQUIRED.value)
    if len(cleaned) > settings.workboard_title_max_chars:
        raise_invalid_input(WorkboardError.TITLE_TOO_LONG.value)
    return cleaned


def clean_description(description: str | None) -> str | None:
    """Validate a description against the published bound.

    Args:
        description: What the caller sent, or None.

    Returns:
        The description, unchanged.

    Raises:
        ValidationError: Longer than ``workboard_description_max_chars``.
    """
    if description is not None and len(description) > settings.workboard_description_max_chars:
        raise_invalid_input(WorkboardError.DESCRIPTION_TOO_LONG.value)
    return description


def clean_done_when(done_when: str | None) -> str | None:
    """Validate a contract « Terminé quand… » against its two published bounds.

    A contract that names no criterion is no contract: it is stored as NULL, so
    « this ticket has a contract » has one spelling.

    Args:
        done_when: What the caller sent, or None.

    Returns:
        The trimmed contract, or None when it names no criterion.

    Raises:
        ValidationError: Longer than ``workboard_done_when_max_chars``, or more
            criteria than ``workboard_contract_max_criteria``.
    """
    if done_when is None:
        return None
    cleaned = done_when.strip()
    if len(cleaned) > settings.workboard_done_when_max_chars:
        raise_invalid_input(WorkboardError.DONE_WHEN_TOO_LONG.value)
    criteria = criteria_of(cleaned)
    if len(criteria) > settings.workboard_contract_max_criteria:
        raise_invalid_input(WorkboardError.TOO_MANY_CRITERIA.value)
    return cleaned if criteria else None


def clean_comment(body: str) -> str:
    """Validate a comment against the published bound.

    Args:
        body: What the caller wrote.

    Returns:
        The trimmed comment.

    Raises:
        ValidationError: Blank, or longer than ``workboard_comment_max_chars``.
    """
    cleaned = body.strip()
    if not cleaned:
        raise_invalid_input(WorkboardError.COMMENT_REQUIRED.value)
    if len(cleaned) > settings.workboard_comment_max_chars:
        raise_invalid_input(WorkboardError.COMMENT_TOO_LONG.value)
    return cleaned


def valid_status(status: str) -> str:
    """Refuse a column the board does not have.

    Args:
        status: The requested column.

    Returns:
        The status.

    Raises:
        ValidationError: When it is not a declared column.
    """
    if status not in _STATUSES:
        raise_invalid_input(WorkboardError.STATUS_INVALID.value)
    return status


def valid_priority(priority: str) -> str:
    """Refuse a priority the board does not have.

    Args:
        priority: The requested level.

    Returns:
        The priority.

    Raises:
        ValidationError: When it is not a declared level.
    """
    if priority not in _PRIORITIES:
        raise_invalid_input(WorkboardError.PRIORITY_INVALID.value)
    return priority


def check_dates(start_at: datetime | None, due_at: datetime | None) -> None:
    """Refuse a deadline that precedes its own start.

    Args:
        start_at: When work may start.
        due_at: When it is due.

    Raises:
        ValidationError: When the pair is inverted.
    """
    if start_at is not None and due_at is not None and due_at < start_at:
        raise_invalid_input(WorkboardError.DATES_INVERTED.value)
