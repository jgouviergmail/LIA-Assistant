"""A correction that names another calendar is applied, or the person is told it was not.

Measured on 2026-12-25: « finalement à 15 h, et mets-le dans mon agenda personnel » changed
the hour and left the event in a calendar shared with other people, without a word. The model
only NAMES a calendar: its id, its name and the source proof are the server's own.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_hitl import HitlMessages
from src.domains.agents.draft_destination import (
    CALENDAR_ASKED_FIELD,
    CALENDARS_SAID_MAX,
    DraftDestination,
    settle_calendar,
)

pytestmark = pytest.mark.unit

_SHARED = DraftDestination(id="shared@group.example.com", name="Family")
_MINE = DraftDestination(id="me@example.com", name="me@example.com", main=True)
_WORK = DraftDestination(id="work@group.example.com", name="Work")
_PLACES = (_SHARED, _MINE, _WORK)

_EVENT: dict[str, Any] = {
    "summary": "Dentist",
    "start_datetime": "2027-01-04T15:00:00",
    "calendar_id": _SHARED.id,
    "calendar_name": _SHARED.name,
    "source_target": {
        "provider": "google_calendar",
        "source_binding": "a" * 64,
        "container_id": _SHARED.id,
    },
}


def _asked(name: object, **fields: Any) -> dict[str, Any]:
    return {**_EVENT, **fields, CALENDAR_ASKED_FIELD: name}


class TestAnotherCalendarOfTheAccount:
    @pytest.mark.parametrize("name", ["Work", "work", " WORK "])
    def test_the_event_goes_there_under_the_proof_of_the_same_account(self, name: str) -> None:
        settled = settle_calendar("event", _asked(name), _PLACES, "fr")

        assert settled.said is None, "the card shows it: there is nothing to add"
        assert settled.content == {
            **_EVENT,
            "calendar_id": _WORK.id,
            "calendar_name": "Work",
            "source_target": {**_EVENT["source_target"], "container_id": _WORK.id},
        }

    def test_the_draft_it_was_asked_of_is_left_as_it_was(self) -> None:
        asked = _asked("Work")
        before = {**asked, "source_target": dict(asked["source_target"])}

        settle_calendar("event", asked, _PLACES, "fr")

        assert asked == before

    def test_of_two_names_that_differ_by_their_case_the_exact_one_is_meant(self) -> None:
        lower = DraftDestination(id="lower@example.com", name="work")

        settled = settle_calendar("event", _asked("Work"), (lower, _WORK), "fr")

        assert settled.content["calendar_id"] == _WORK.id

    def test_the_one_it_already_goes_in_changes_nothing(self) -> None:
        settled = settle_calendar("event", _asked("family"), _PLACES, "fr")

        assert (settled.content, settled.said) == (_EVENT, None)


class TestNoCalendarWasNamed:
    @pytest.mark.parametrize("name", [None, "", "  ", 0, ["Work"]])
    def test_nothing_is_changed_and_nothing_is_said(self, name: object) -> None:
        settled = settle_calendar("event", _asked(name), _PLACES, "fr")

        assert (settled.content, settled.said) == (_EVENT, None)

    def test_a_draft_that_is_no_event_keeps_every_field_it_has(self) -> None:
        """A field of that name is another draft's own business."""
        settled = settle_calendar("sms", {"body": "x", CALENDAR_ASKED_FIELD: "Work"}, (), "fr")

        assert (settled.content, settled.said) == (
            {"body": "x", CALENDAR_ASKED_FIELD: "Work"},
            None,
        )


class TestACalendarItCannotGoIn:
    @pytest.mark.parametrize(
        "places", [_PLACES, (*_PLACES, _WORK.model_copy(update={"id": "two@example.com"}))]
    )
    def test_the_event_stays_where_it_was_and_the_person_is_told(
        self, places: tuple[DraftDestination, ...]
    ) -> None:
        name = "Work" if len(places) > len(_PLACES) else "Tennis"

        settled = settle_calendar("event", _asked(name, summary="Dentist, 15 h"), places, "fr")

        assert settled.content == {**_EVENT, "summary": "Dentist, 15 h"}, "the rest is applied"
        assert settled.said is not None
        assert f"«\u00a0{name}\u00a0»" in settled.said and "«\u00a0Family\u00a0»" in settled.said
        assert "Family, me@example.com" in _read(settled.said), "what it can go in is offered"

    def test_past_the_ones_it_names_the_others_are_counted(self) -> None:
        many = tuple(
            DraftDestination(id=f"{n}@example.com", name=f"Calendar {n}")
            for n in range(CALENDARS_SAID_MAX + 3)
        )

        said = settle_calendar("event", _asked("Tennis"), many, "en").said

        assert said is not None
        assert f"Calendar {CALENDARS_SAID_MAX - 1}" in said
        assert f"Calendar {CALENDARS_SAID_MAX}" not in said
        assert "3" in said.rsplit(f"Calendar {CALENDARS_SAID_MAX - 1}", 1)[1]

    def test_a_calendar_s_name_is_drawn_as_a_name(self) -> None:
        """Whoever shares a calendar chose its name: it draws no link and opens no line."""
        hostile = DraftDestination(id="h@example.com", name="**x**\n# [click](https://e.example)")

        said = settle_calendar("event", _asked("*Tennis*\n> y"), (hostile,), "en").said

        assert said is not None
        assert "\n" not in said
        assert "**x**" not in said and "](" not in said and "*Tennis*" not in said

    def test_a_name_of_any_length_stays_a_name_in_the_sentence(self) -> None:
        endless = "Calendar " * 40

        said = settle_calendar(
            "event", _asked("Tennis"), (DraftDestination(id="e@example.com", name=endless),), "en"
        ).said

        assert said is not None
        assert "Calendar" in said and len(said) < len(endless)

    @pytest.mark.parametrize(
        ("content", "places"),
        [
            (_asked("Work"), ()),
            ({k: v for k, v in _asked("Work").items() if k != "source_target"}, _PLACES),
            (_asked("Work", source_target={"provider": "google_calendar"}), _PLACES),
            ({k: v for k, v in _asked("Work").items() if k != "calendar_name"}, _PLACES),
        ],
        ids=[
            "a card prepared without them",
            "no proof",
            "an unreadable proof",
            "a card that names none",
        ],
    )
    def test_a_card_that_does_not_hold_its_calendars_says_what_to_do_instead(
        self, content: dict[str, Any], places: tuple[DraftDestination, ...]
    ) -> None:
        settled = settle_calendar("event", content, places, "fr")

        assert settled.said == HitlMessages.get_draft_calendar_fixed("fr")
        assert settled.content["calendar_id"] == _SHARED.id
        assert CALENDAR_ASKED_FIELD not in settled.content


class TestAnEventThatExists:
    @pytest.mark.parametrize("draft_type", ["event_update", "event_delete"])
    def test_it_stays_in_its_calendar_and_the_person_is_told(self, draft_type: str) -> None:
        settled = settle_calendar(draft_type, _asked("Work"), (), "fr")

        assert settled.content == _EVENT
        assert settled.said == HitlMessages.get_draft_calendar_stays("fr")


class TestTheSentences:
    @pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
    def test_each_is_said_in_the_person_s_language(self, language: str) -> None:
        kept = settle_calendar("event", _asked("Tennis"), _PLACES, language).said
        said = [
            kept,
            HitlMessages.get_draft_calendar_fixed(language),
            HitlMessages.get_draft_calendar_stays(language),
        ]

        assert all(said) and len(set(said)) == len(said)
        assert "{" not in "".join(str(each) for each in said)
        if language != "en":
            english = settle_calendar("event", _asked("Tennis"), _PLACES, "en").said
            assert kept != english


def _read(said: str) -> str:
    """The sentence as the chat draws it: a name's own signs are written as references."""
    from src.domains.shared.markdown_literal import read_as_markdown

    return read_as_markdown(said)
