"""The cards of the habit operations (ADR-410).

A habit is stored as a kind and a key — a recurring request about some domains
(``email+contact``), or a window of the day LIA sees the person active in
(``weekday:morning``). Nobody reads a key: the card names the habit in words,
under the label of its kind. Pausing, blocking and removing a habit do not mean
the same thing for what LIA will learn next, which no row shows: the card says
it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.core.i18n_treatments import render_treatment_domain
from src.domains.agents.application.cards.engine import choice_words
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    View,
    said_when_it_is,
    said_when_positive,
)
from src.domains.agents.display.icons import Icons

_FAMILY: Final = "habit"

_ONE: Final = "habit"
_ALL: Final = "habit_data"
_RECOMPUTED: Final = "habit_recompute"

#: The interface's own names of a habit's states (``setting_choices.json``).
_STATES: Final = "habits.status"

_RECURRING_REQUEST: Final = "recurring_request"
_ACTIVE_WINDOW: Final = "active_window"
#: Between the domains of one request, and between the day class and the part of the day.
_DOMAINS_APART: Final = "+"
_WINDOW_APART: Final = ":"


def _kind_and_key(habit: object) -> tuple[str, str]:
    """The two values a habit is identified by."""
    if not isinstance(habit, Mapping):
        raise ValueError("A habit card with no habit")
    kind, key = habit.get("kind"), habit.get("key")
    if not isinstance(kind, str) or not isinstance(key, str):
        raise ValueError("A habit with no kind or no key")
    return kind, key


def _recurring_request(habit: object, context: CardContext) -> str:
    """What a recurring request is about, in LIA's own names of its domains."""
    kind, key = _kind_and_key(habit)
    if kind != _RECURRING_REQUEST:
        return ""
    return ", ".join(
        render_treatment_domain(domain, context.language) for domain in key.split(_DOMAINS_APART)
    )


#: A day class and a part of the day as the habits screen names them (``setting_choices``).
_DAY_CLASSES: Final = "habits.day_class"
_PARTS: Final = "habits.part"


def _active_window(habit: object, context: CardContext) -> str:
    """When LIA sees the person active (« Semaine · matin »)."""
    kind, key = _kind_and_key(habit)
    if kind != _ACTIVE_WINDOW:
        return ""
    days, _, part = key.partition(_WINDOW_APART)
    return " · ".join(
        (choice_words(_DAY_CLASSES, days, context), choice_words(_PARTS, part, context))
    )


#: A habit named in words, under the label of its kind: one of the two speaks.
_NAMED: Final = (
    Fact(
        _ONE,
        "card.label.recurring_request",
        Kind.OWN,
        words=_recurring_request,
        reads=("kind", "key"),
    ),
    Fact(
        _ONE,
        "card.label.active_window",
        Kind.OWN,
        words=_active_window,
        reads=("kind", "key"),
        icon=Icons.SCHEDULE,
    ),
)

HABIT_VIEWS: Final[Mapping[str, View]] = {
    "habits.status": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_NAMED,
            Fact(f"{_ONE}.status", "card.label.status", Kind.CHOICE, choices=_STATES),
        ),
        consequences=(
            Consequence("card.note.habit_paused", f"{_ONE}.status", said_when_it_is("paused")),
            Consequence(
                "card.note.habit_blocked",
                f"{_ONE}.status",
                said_when_it_is("blocked"),
                Icons.WARNING,
            ),
        ),
    ),
    "habits.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=_NAMED,
        consequences=(Consequence("card.note.habit_relearnable"),),
    ),
    "habits.forget": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            # The whole count is said even at zero: forgetting nothing is worth knowing.
            Fact(f"{_ALL}.habits", "card.label.habits"),
            Fact(f"{_ALL}.activity_days", "card.label.activity_days", Kind.COUNT),
        ),
        consequences=(
            Consequence(
                "card.note.rhythm_erased", f"{_ALL}.profiles", said_when_positive, Icons.WARNING
            ),
            Consequence("card.note.relearn_possible"),
        ),
    ),
    "habits.recompute": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_RECOMPUTED}.habits_enabled", "application_field_habits_enabled"),
            Fact(f"{_RECOMPUTED}.timezone", "card.label.timezone", icon=Icons.PUBLIC),
        ),
    ),
}
