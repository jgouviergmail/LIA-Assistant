"""The tasks card's assembly: what every list gave, as the card shows it (2026-11-10).

Each task names its own list, by its real id and its name, as the walk stamped it; one order
runs across the lists; what is done never stands on the card.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from src.core.field_names import FIELD_TASK_LIST_ID, FIELD_TASK_LIST_NAME
from src.domains.briefing.formatters import format_task_item
from src.domains.briefing.schemas import TaskItem
from src.domains.briefing.tasks_card import card_items, card_rows, in_window, provider_due_max

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
TODAY = date(2026, 11, 10)
HORIZON = 7


def _task(title: str, offset: int | None, list_id: str = "l-home", **extra: Any) -> dict[str, Any]:
    due = (
        None if offset is None else f"{(TODAY + timedelta(days=offset)).isoformat()}T00:00:00.000Z"
    )
    return {
        "id": title,
        "title": title,
        "status": "needsAction",
        "due": due,
        FIELD_TASK_LIST_ID: list_id,
        FIELD_TASK_LIST_NAME: list_id.removeprefix("l-").title(),
        **extra,
    }


class TestCardItems:
    def test_one_order_runs_across_the_lists_each_task_naming_its_own(self) -> None:
        tasks = [
            _task("tomorrow", 1),
            _task("undated", None),
            _task("late", -3, "l-work"),
            _task("today", 0, "l-work"),
        ]

        items = card_items(tasks, today=TODAY, zone=PARIS)

        assert [(item.title, item.list_id, item.list_name) for item in items] == [
            ("late", "l-work", "Work"),
            ("today", "l-work", "Work"),
            ("tomorrow", "l-home", "Home"),
            ("undated", "l-home", "Home"),
        ]

    def test_what_is_done_never_stands_on_the_card(self) -> None:
        tasks = [_task("done", -1, status="completed"), _task("open", 0)]

        items = card_items(tasks, today=TODAY, zone=PARIS)

        assert [item.title for item in items] == ["open"]

    def test_a_task_whose_list_has_no_name_names_none(self) -> None:
        [item] = card_items(
            [{**_task("open", 0), FIELD_TASK_LIST_NAME: None}], today=TODAY, zone=PARIS
        )

        assert (item.list_id, item.list_name) == ("l-home", None)

    def test_no_task_is_an_empty_card(self) -> None:
        assert card_items([], today=TODAY, zone=PARIS) == []


def _item(title: str, offset: int | None) -> TaskItem:
    return TaskItem(
        title=title,
        due_date_iso=None if offset is None else (TODAY + timedelta(days=offset)).isoformat(),
        days_until_due=offset,
        overdue=offset is not None and offset < 0,
        id=title,
    )


class TestWindow:
    """The window is the person's days: late, today, and the next ``HORIZON`` days."""

    @pytest.mark.parametrize(
        ("offset", "inside"),
        [(-400, True), (-1, True), (0, True), (1, True), (HORIZON, True), (HORIZON + 1, False)],
    )
    def test_a_dated_task_stands_in_it_up_to_the_last_day(self, offset: int, inside: bool) -> None:
        assert in_window(_item("t", offset), HORIZON) is inside

    def test_an_undated_task_is_outside_it(self) -> None:
        assert in_window(_item("t", None), HORIZON) is False


class TestProviderBound:
    """The bound a list is asked is more permissive than the window, in every zone."""

    def test_it_is_the_start_of_the_day_after_the_window_in_utc(self) -> None:
        assert provider_due_max(TODAY, HORIZON) == "2026-11-18T00:00:00Z"

    @pytest.mark.parametrize(
        "zone", ["Pacific/Kiritimati", "Europe/Paris", "America/Los_Angeles", "Etc/GMT+12"]
    )
    def test_every_due_of_the_windows_last_day_is_asked_whatever_the_zone(self, zone: str) -> None:
        """A To Do due is its local midnight written in UTC: the window's last day, read in
        the zone furthest west (UTC-12) or east (UTC+14), stays under the bound, and so does
        a Google due (the day at 00:00 UTC)."""
        local = ZoneInfo(zone)
        last_day = TODAY + timedelta(days=HORIZON)
        to_do_due = datetime(last_day.year, last_day.month, last_day.day, tzinfo=local)
        bound = datetime.strptime(provider_due_max(TODAY, HORIZON), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=UTC
        )
        google_due = datetime(last_day.year, last_day.month, last_day.day, tzinfo=UTC)

        assert to_do_due.astimezone(UTC) <= bound
        assert google_due <= bound

    def test_the_day_after_the_window_asked_by_the_bound_is_dropped_by_the_window(self) -> None:
        """What the wider bound lets through, the window drops: day ``HORIZON + 1`` at 00:00 UTC
        is a Google due the provider may hand back."""
        task = {
            "id": "after",
            "title": "after",
            "status": "needsAction",
            "due": provider_due_max(TODAY, HORIZON).replace("Z", ".000Z"),
        }
        item = format_task_item(task, TODAY, zone=PARIS)

        assert item is not None and item.days_until_due == HORIZON + 1
        assert in_window(item, HORIZON) is False


class TestCardRows:
    """Today and the coming days are never cut; the late ones are held to a count."""

    def test_the_coming_days_stand_beside_more_late_tasks_than_the_card_shows(self) -> None:
        late = [_item(f"late{i}", -20 + i) for i in range(12)]
        coming = [_item("today", 0), _item("tomorrow", 1), _item("in a week", HORIZON)]

        rows = card_rows([*late, *coming], overdue_max=10)

        assert [row.title for row in rows] == [
            *(f"late{i}" for i in range(10)),
            "today",
            "tomorrow",
            "in a week",
        ]

    def test_without_late_tasks_every_coming_one_is_shown(self) -> None:
        coming = [_item(f"day{i}", i) for i in range(HORIZON + 1)]

        assert card_rows(coming, overdue_max=1) == coming

    def test_late_tasks_under_the_count_are_all_shown(self) -> None:
        items = [_item("late", -2), _item("today", 0)]

        assert card_rows(items, overdue_max=10) == items
