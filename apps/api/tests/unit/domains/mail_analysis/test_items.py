"""What a mail brings to its reader's calendar and lists, whatever its category (``items``).

Measured 2026-11-24 on a dev account: « Paul et sa femme nous invitent le 05/12. Penser à
leur acheter des fleurs » was read as information, its appointment lost because it gave no
time, and « buy flowers » as a reminder with nothing to name it. A mail sits in one place of
the table, but it may bring an appointment AND something to do for it.
"""

from __future__ import annotations

from datetime import date, time

import pytest

from src.core.constants import (
    MAIL_ANALYSIS_ITEM_FIELD_MAX_CHARS,
    MAIL_ANALYSIS_ITEM_TITLE_MAX_CHARS,
    MAIL_ANALYSIS_ITEMS_MAX,
)
from src.domains.mail_analysis.items import MailItem, MailSortItem, appointment, settle_items
from src.domains.mail_analysis.vocabulary import MailNeed

pytestmark = pytest.mark.unit

TODAY = date(2026, 11, 24)


def _answered(**fields: str) -> MailSortItem:
    return MailSortItem.model_validate(fields)


class TestWhatTheMailBrings:
    def test_an_invitation_on_a_day_without_a_time_keeps_its_day(self) -> None:
        items, refused = settle_items(
            [
                _answered(
                    kind="event", title="Dîner chez Paul Martin", day="2026-12-05", person="Paul"
                ),
                _answered(kind="task", title="Acheter des fleurs", day="2026-12-05"),
            ],
            TODAY,
        )

        assert items == (
            MailItem(
                kind=MailNeed.EVENT,
                title="Dîner chez Paul Martin",
                day=date(2026, 12, 5),
                at=None,
                place="",
                person="Paul",
            ),
            MailItem(
                kind=MailNeed.TASK,
                title="Acheter des fleurs",
                day=date(2026, 12, 5),
                at=None,
                place="",
                person="",
            ),
        )
        assert refused is False

    def test_a_time_is_kept_on_its_day(self) -> None:
        items, _ = settle_items(
            [_answered(kind="event", title="Budget", day="2026-11-26", time="9:30")], TODAY
        )

        assert (items[0].day, items[0].at) == (date(2026, 11, 26), time(9, 30))

    @pytest.mark.parametrize("written", ["", "7pm", "25:00", "09:75", "midi"])
    def test_a_time_that_is_none_is_no_time(self, written: str) -> None:
        items, _ = settle_items(
            [_answered(kind="event", title="Budget", day="2026-11-26", time=written)], TODAY
        )

        assert items[0].at is None

    def test_a_time_stands_only_on_a_day(self) -> None:
        items, refused = settle_items(
            [_answered(kind="event", title="Budget", time="09:30")], TODAY
        )

        assert (items[0].day, items[0].at, refused) == (None, None, False)

    def test_a_day_in_the_past_is_refused_never_repaired(self) -> None:
        items, refused = settle_items(
            [_answered(kind="event", title="Budget", day="2025-11-26", time="09:30")], TODAY
        )

        # The appointment stays, to be dated by the person; its day is no guess.
        assert (items[0].title, items[0].day, items[0].at, refused) == ("Budget", None, None, True)

    def test_today_is_no_past(self) -> None:
        items, refused = settle_items(
            [_answered(kind="reminder", title="Appeler", day="2026-11-24")], TODAY
        )

        assert (items[0].day, refused) == (TODAY, False)

    @pytest.mark.parametrize("kind", ["reply", "meeting", "", "information"])
    def test_a_kind_off_the_vocabulary_is_no_item(self, kind: str) -> None:
        assert settle_items([_answered(kind=kind, title="Budget")], TODAY) == ((), False)

    def test_a_kind_is_read_whatever_its_case(self) -> None:
        items, _ = settle_items([_answered(kind=" Event ", title="Budget")], TODAY)

        assert items[0].kind is MailNeed.EVENT

    def test_nothing_to_name_is_nothing_to_create(self) -> None:
        assert settle_items([_answered(kind="task", title="   ")], TODAY) == ((), False)

    def test_each_item_once(self) -> None:
        items, _ = settle_items(
            [
                _answered(kind="task", title="Acheter des fleurs"),
                _answered(kind="task", title="acheter des FLEURS "),
                _answered(kind="reminder", title="Acheter des fleurs"),
            ],
            TODAY,
        )

        assert [item.kind for item in items] == [MailNeed.TASK, MailNeed.REMINDER]

    def test_the_first_ones_are_kept_up_to_the_bound(self) -> None:
        answers = [
            _answered(kind="task", title=f"Tâche {index}")
            for index in range(MAIL_ANALYSIS_ITEMS_MAX + 2)
        ]

        items, _ = settle_items(answers, TODAY)

        assert [item.title for item in items] == [
            f"Tâche {index}" for index in range(MAIL_ANALYSIS_ITEMS_MAX)
        ]

    def test_a_thing_past_the_bound_refuses_nothing(self) -> None:
        answers = [
            _answered(kind="task", title=f"Tâche {index}")
            for index in range(MAIL_ANALYSIS_ITEMS_MAX)
        ] + [_answered(kind="event", title="Ancien", day="2025-01-01")]

        _, refused = settle_items(answers, TODAY)

        # A day left out with its item is no day the row refused.
        assert refused is False

    def test_every_word_is_bounded(self) -> None:
        long = "mot " * 100
        items, _ = settle_items(
            [_answered(kind="event", title=long, place=long, person=long)], TODAY
        )

        assert len(items[0].title) <= MAIL_ANALYSIS_ITEM_TITLE_MAX_CHARS
        assert len(items[0].place) <= MAIL_ANALYSIS_ITEM_FIELD_MAX_CHARS
        assert len(items[0].person) <= MAIL_ANALYSIS_ITEM_FIELD_MAX_CHARS


class TestTheAppointment:
    def test_it_is_the_first_event_with_a_day(self) -> None:
        items, _ = settle_items(
            [
                _answered(kind="task", title="Acheter des fleurs", day="2026-12-05"),
                _answered(kind="event", title="Visite", person="Léa"),
                _answered(kind="event", title="Dîner", day="2026-12-05"),
            ],
            TODAY,
        )

        assert appointment(items) == items[2]

    def test_a_mail_bringing_no_dated_event_sets_none(self) -> None:
        items, _ = settle_items([_answered(kind="event", title="Visite")], TODAY)

        assert appointment(items) is None
        assert appointment(()) is None
