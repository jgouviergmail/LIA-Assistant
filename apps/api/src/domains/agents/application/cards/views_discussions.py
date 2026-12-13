"""The cards of the proactive discussions' operations: their settings and their context (ADR-410).

The settings read in their screen's words (« Données autorisées », « Sujets
sensibles »); the context is counted, its items named by their summary. What no
row shows is said: a purge that is final or finds nothing, a rebuild that reads
the sources again and is paid for.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_it_is,
    said_when_positive,
)
from src.domains.agents.application.cards.shared import PERMANENT

__all__ = [
    "DISCUSSION_VIEWS",
    "daily_max_words",
    "hour_words",
    "summaries_words",
    "usability_words",
]

_FAMILY: Final = "discussion"

_PREFERENCES: Final = "discussion_preferences"
_PURGE: Final = "discussion_context_purge"
_REBUILD: Final = "discussion_context_rebuild"
_USE: Final = "discussion_context_use"

#: What a daily maximum nobody set stands for (``Fact.nothing``): no limit.
_NO_LIMIT: Final = "none"
#: The hours of a day: an hour of the day is below this.
_HOURS_A_DAY: Final = 24


def daily_max_words(value: object, context: CardContext) -> str:
    """The most discussions a day; none: « Sans limite »."""
    if value == _NO_LIMIT:
        return context.labels["card.word.no_limit"]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("A daily maximum that is not a whole number")
    return str(value)


def hour_words(value: object, context: CardContext) -> str:
    """An hour of the day the window starts or ends at, as a time of day (« 09:00 »).

    Never a duration's words: « 9 h » would read as nine hours in English.
    """
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < _HOURS_A_DAY:
        raise ValueError("An hour that is not an hour of the day")
    return f"{value:02d}:00"


def usability_words(value: object, context: CardContext) -> str:
    """Whether an item serves the discussions: as it stands, or as the command sets it."""
    if not isinstance(value, Mapping):
        raise ValueError("A context item that is not a record")
    usable = value.get("usable", value.get("currently_usable"))
    if not isinstance(usable, bool):
        raise ValueError("A context item whose use is unknown")
    return context.labels["card.word.usable" if usable else "card.word.not_usable"]


def summaries_words(value: object, context: CardContext) -> str:
    """The items a purge names, one per line."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("Summaries that are not a list of texts")
    return "\n".join(value)


DISCUSSION_VIEWS: Final[Mapping[str, View]] = {
    "proactive_discussions.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_PREFERENCES}.enabled", "card.label.discussions_allowed", show=Show.CHANGED),
            Fact(
                f"{_PREFERENCES}.daily_max",
                "card.label.daily_max",
                Kind.OWN,
                Show.CHANGED,
                words=daily_max_words,
                nothing=_NO_LIMIT,
            ),
            Fact(
                f"{_PREFERENCES}.start_hour",
                "card.label.window_start",
                Kind.OWN,
                Show.CHANGED,
                words=hour_words,
            ),
            Fact(
                f"{_PREFERENCES}.end_hour",
                "card.label.window_end",
                Kind.OWN,
                Show.CHANGED,
                words=hour_words,
            ),
            Fact(
                f"{_PREFERENCES}.sources",
                "card.label.allowed_sources",
                Kind.CHOICE,
                Show.CHANGED,
                choices="discussions.source",
            ),
            Fact(
                f"{_PREFERENCES}.sensitive_topics",
                "card.label.sensitive_topics_allowed",
                Kind.CHOICE,
                Show.CHANGED,
                choices="discussions.topic",
            ),
            Fact(
                f"{_PREFERENCES}.forbidden_topics", "card.label.forbidden_topics", show=Show.CHANGED
            ),
            Fact(
                f"{_PREFERENCES}.paused_until", "card.label.paused_until", Kind.MOMENT, Show.CHANGED
            ),
        ),
    ),
    "discussion_context.purge": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(
                f"{_PURGE}.summaries", "card.label.items_to_purge", Kind.OWN, words=summaries_words
            ),
            Fact(f"{_PURGE}.affected_count", "card.label.items_concerned", Kind.COUNT),
        ),
        consequences=(
            Consequence(
                PERMANENT.label, f"{_PURGE}.affected_count", said_when_positive, icon=PERMANENT.icon
            ),
            Consequence(
                "card.note.nothing_to_purge", f"{_PURGE}.affected_count", said_when_it_is(0)
            ),
        ),
    ),
    "discussion_context.rebuild": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(Fact(f"{_REBUILD}.count", "card.label.context_items", Kind.COUNT),),
        hidden={_REBUILD: "the act itself: the title names it"},
        consequences=(Consequence("card.note.rebuild_counts"),),
    ),
    "discussion_context.use": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_USE}.summary", "card.label.context_item", Kind.BLOCK, Show.ALWAYS),
            Fact(
                _USE,
                "card.label.usability",
                Kind.OWN,
                Show.ALWAYS,
                words=usability_words,
                reads=("usable", "currently_usable"),
            ),
        ),
    ),
}
