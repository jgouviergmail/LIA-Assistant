"""The tasks card's assembly: what every list gave, as the card shows it (2026-11-10).

The card gathers every list of the tasks provider (``fetchers.fetch_tasks`` reads them through
the one walk, ``connectors/clients/task_lists``, which stamps each task with its own list).
What is decided here is pure: which tasks stand on the card and in what order, each naming its
list by its real id, where the Tools open it.

The card's window is the person's DAYS (owner, 2026-12-02, « to anticipate »): what is late,
what is due today and what is due within the next ``briefing_tasks_horizon_days`` days. The
provider is asked a wider bound (:func:`provider_due_max`) and :func:`in_window` decides: an
instant the provider compares cannot say a person's day, and a narrowing filter stays more
permissive than its decider (ADR-276). The rows of today and of the coming days are never cut:
only the late ones, unbounded in the past, are held to a count (:func:`card_rows`).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

from src.core.field_names import FIELD_TASK_LIST_ID, FIELD_TASK_LIST_NAME
from src.domains.briefing.formatters import format_task_item
from src.domains.briefing.schemas import TaskItem


def card_items(tasks: Iterable[dict[str, Any]], *, today: date, zone: tzinfo) -> list[TaskItem]:
    """Every list's pending tasks as card items, in the card's order.

    Args:
        tasks: The tasks read, each carrying its own list (``EveryTaskList.tasks``).
        today: The person's today.
        zone: The account's zone, which a To Do due is read in.

    Returns:
        The items, overdue first (the oldest first), then by due day; the undated last.
    """
    items = [
        item
        for task in tasks
        if (
            item := format_task_item(
                task,
                today,
                zone=zone,
                list_id=task.get(FIELD_TASK_LIST_ID),
                list_name=task.get(FIELD_TASK_LIST_NAME),
            )
        )
        is not None
    ]
    items.sort(key=_card_order)
    return items


def provider_due_max(today: date, horizon_days: int) -> str:
    """The due bound each list is asked, more permissive than :func:`in_window`.

    A Google due is its day at 00:00 UTC; a To Do due is its local midnight written in UTC,
    which for the window's last day is at most that day's 12:00 UTC (the zones furthest
    west). The start of the next day in UTC keeps every due of the window wherever the
    person lives; what a provider hands back beyond it is dropped by :func:`in_window`.

    Args:
        today: The person's today.
        horizon_days: How many days after today the window holds.

    Returns:
        An RFC 3339 instant in UTC, as both providers accept it.
    """
    after_window = today + timedelta(days=horizon_days + 1)
    return datetime.combine(after_window, time.min, tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def in_window(item: TaskItem, horizon_days: int) -> bool:
    """Whether a task stands in the card's window: late, due today, or within the horizon.

    Args:
        item: A pending task, its due day read in the person's zone.
        horizon_days: How many days after today the window holds.

    Returns:
        True for a dated task due at most ``horizon_days`` days after today; an undated task
        is outside the card's window.
    """
    return item.days_until_due is not None and item.days_until_due <= horizon_days


def card_rows(items: list[TaskItem], *, overdue_max: int) -> list[TaskItem]:
    """The card's rows: every task of today and of the coming days, the late ones up to a count.

    The late ones come first, the oldest first (the card's order); past ``overdue_max`` the
    card says how many more there are (``TasksData.overdue_count``), never a task due today
    or within the horizon is cut for them (owner, 2026-12-02).

    Args:
        items: The window's tasks, in the card's order (:func:`card_items`).
        overdue_max: How many late tasks the card shows at most.

    Returns:
        The rows, in the card's order.
    """
    late = [item for item in items if item.overdue]
    return [*late[:overdue_max], *(item for item in items if not item.overdue)]


def _card_order(item: TaskItem) -> tuple[bool, int]:
    return item.days_until_due is None, item.days_until_due or 0


__all__ = ["card_items", "card_rows", "in_window", "provider_due_max"]
