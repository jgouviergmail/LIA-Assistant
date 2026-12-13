"""The cards of the habit operations, read as a person reads them.

A habit is stored as a kind and a key (``recurring_request`` / ``email``,
``active_window`` / ``weekday:morning``): its card names it in words. Each case
takes a real draft of the recorded corpus and sets the values it speaks of.
"""

from __future__ import annotations

from typing import get_args

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.application.setting_choices import setting_choices
from src.domains.agents.display.icons import Icons
from src.domains.habits.needs import PartOfDay
from src.domains.habits.rhythm import DAY_CLASSES
from tests.unit.domains.agents.application.cards.drafts import recorded, with_values
from tests.unit.domains.agents.application.cards.reading import (
    CHANGED,
    LANGUAGES,
    REMOVED,
    card,
    facts,
    head,
    speaks_its_language,
    warned,
)

pytestmark = pytest.mark.unit

LOOP = "\N{CLOCKWISE RIGHTWARDS AND LEFTWARDS OPEN CIRCLE ARROWS}"
OPERATIONS = ("habits.status", "habits.delete", "habits.forget", "habits.recompute")


def _status(new: str, *, old: str = "active", kind: str, key: str) -> dict[str, object]:
    """A stored habit whose status goes from ``old`` to ``new``."""
    stored = {"kind": kind, "key": key, "status": old}
    content = with_values(recorded("habits.status"), "habit", stored, sides=("before", "after"))
    content = with_values(content, "habit.expected", stored, sides=("intent",))
    content = with_values(content, "habit", {"status": new}, sides=("after",))
    return with_values(content, "habit.status", {"status": new}, sides=("intent",))


def _removal(kind: str, key: str) -> dict[str, object]:
    return with_values(
        recorded("habits.delete"), "habit", {"kind": kind, "key": key}, sides=("before", "intent")
    )


class TestStatus:
    def test_a_pause_names_the_habit_and_says_what_a_pause_keeps(self) -> None:
        spec = card(_status("paused", kind="recurring_request", key="email"))
        assert head(spec) == ("Modifier le statut d’une habitude", f"{CHANGED}{LOOP}", Icons.EDIT)
        assert facts(spec) == [("Demande récurrente", "E-mails"), ("État", "Active → En pause")]
        assert warned(spec) == ["En pause, elle n’est plus utilisée mais reste observée."]

    def test_a_block_says_the_habit_will_no_longer_be_learned(self) -> None:
        spec = card(_status("blocked", kind="recurring_request", key="email+contact"))
        assert facts(spec) == [
            ("Demande récurrente", "E-mails, Contacts"),
            ("État", "Active → Bloquée"),
        ]
        assert warned(spec) == ["Bloquée, elle ne sera plus apprise."]

    def test_a_resumed_habit_warns_of_nothing(self) -> None:
        spec = card(_status("active", old="paused", kind="active_window", key="weekday:morning"))
        assert facts(spec) == [
            ("Plage d’activité", "Semaine · matin"),
            ("État", "En pause → Active"),
        ]
        assert warned(spec) == []


class TestRemoval:
    def test_a_removal_names_the_habit_and_says_it_may_come_back(self) -> None:
        spec = card(_removal("active_window", "weekend:evening"))
        assert head(spec) == ("Supprimer une habitude", f"{REMOVED}{LOOP}", Icons.DELETE)
        assert facts(spec) == [("Plage d’activité", "Week-end · soir")]
        assert warned(spec) == ["Supprimée, cette habitude pourra être réapprise."]

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_an_active_window_reads_as_the_habits_screen_names_it(self, language: Language) -> None:
        """The day class and the part of the day in the habits screen's words (ADR-410)."""
        screen = setting_choices()
        classes, parts = screen["habits.day_class"][language], screen["habits.part"][language]
        for day_class in DAY_CLASSES:
            for part in get_args(PartOfDay):
                spec = card(_removal("active_window", f"{day_class}:{part}"), language)
                assert facts(spec)[0][1] == f"{classes[day_class]} · {parts[part]}"


class TestForgetting:
    def test_forgetting_counts_what_goes_and_says_the_rhythm_goes_too(self) -> None:
        content = with_values(
            recorded("habits.forget"),
            "habit_data",
            {"habits": 203, "profiles": 1, "activity_days": 56},
            sides=("before", "intent"),
        )
        spec = card(content)
        assert head(spec) == (
            "Oublier toutes les habitudes apprises",
            f"{REMOVED}{LOOP}",
            Icons.DELETE,
        )
        assert facts(spec) == [("Habitudes", "203"), ("Jours d’activité", "56")]
        assert warned(spec) == [
            "Ton profil de rythme est effacé aussi.",
            "LIA pourra les réapprendre à partir de ton historique.",
        ]

    def test_with_no_rhythm_learned_nothing_is_said_of_it(self) -> None:
        content = with_values(
            recorded("habits.forget"),
            "habit_data",
            {"habits": 1, "profiles": 0, "activity_days": 0},
            sides=("before", "intent"),
        )
        spec = card(content)
        assert facts(spec) == [("Habitudes", "1")]
        assert warned(spec) == ["LIA pourra les réapprendre à partir de ton historique."]


class TestRecompute:
    def test_a_recompute_says_whether_learning_is_on_and_in_which_zone(self) -> None:
        content = with_values(
            recorded("habits.recompute"),
            "habit_recompute",
            {"habits_enabled": True, "timezone": "Europe/Paris"},
            sides=("before", "after", "intent"),
        )
        spec = card(content)
        assert head(spec) == ("Recalculer tes habitudes", LOOP, Icons.DATE_RANGE)
        assert facts(spec) == [
            ("Apprentissage des habitudes", "Oui"),
            ("Fuseau horaire", "Europe/Paris"),
        ]
        assert warned(spec) == []


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
