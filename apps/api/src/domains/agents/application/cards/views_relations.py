"""The cards of the Relations operations: context, debriefs, favourites, groupings, settings (ADR-410).

A relation is named by the name it is filed under. What LIA reads for it is said
in the Relations screen's own words (its sections, the direction of exchanges,
the role in meetings); what no row shows is said: a read past the caches, a
paid writing, a favourite the grouped names lose, debriefs a regrouping removes.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.engine import WORD_NOTHING, choice_words, enumerated
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    OwnWords,
    Show,
    View,
    said_when_empty,
    said_when_false,
    said_when_it_is,
)
from src.domains.agents.display.icons import Icons

__all__ = ["RELATION_VIEWS", "WORD_BY_DEFAULT"]

#: The word a setting nobody chose reads as: the screen's defaults apply.
WORD_BY_DEFAULT: Final = "card.word.by_default"

_FAMILY: Final = "relation"

_CONTEXT: Final = "relation_context"
_DEBRIEF: Final = "relation_debrief"
_FAVORITE: Final = "relation_favorite"
_GROUPING: Final = "relation_grouping"
_SCOPE: Final = "relation_overview_scope"
_DEBRIEF_SWITCH: Final = "relation_debrief_enabled"

_WRITING_COUNTS: Final = Consequence("card.note.writing_counts")


def _person(path: str) -> Fact:
    return Fact(path, "card.label.person", show=Show.ALWAYS, icon=Icons.PERSON)


#: The scope's fields, each under its label, in the screen's words (``None``: a count).
_SCOPE_FIELDS: Final[tuple[tuple[str, str, str | None], ...]] = (
    ("sections", "card.label.sections", "relations.section"),
    ("directions", "card.label.directions", "relations.direction"),
    ("roles", "card.label.roles", "relations.role"),
    ("max_items", "card.label.max_items", None),
)
#: What a scope nobody set stands for (``Fact.nothing``): the screen's defaults.
_DEFAULT: Final = "default"


def _scope(root: str) -> tuple[Fact, ...]:
    """What a debrief reads, in the screen's words, field by field."""
    return tuple(
        Fact(
            f"{root}.{field}",
            label,
            Kind.CHOICE if vocabulary else Kind.AUTO,
            choices=vocabulary,
        )
        for field, label, vocabulary in _SCOPE_FIELDS
    )


def _scope_field_words(field: str, vocabulary: str | None) -> OwnWords:
    """The words of one field of the 360° scope, read from the scope as a whole.

    A scope nobody set is the screen's defaults (« Par défaut »), never nothing;
    a list set empty selects nothing (« rien »).
    """

    def words(value: object, context: CardContext) -> str:
        if value == _DEFAULT:
            return context.labels[WORD_BY_DEFAULT]
        if not isinstance(value, Mapping):
            raise ValueError("A scope that is not a record")
        chosen = value.get(field)
        if chosen is None:
            return context.labels[WORD_BY_DEFAULT]
        if vocabulary is None:
            if isinstance(chosen, bool) or not isinstance(chosen, int):
                raise ValueError("A number of items that is not a whole number")
            return str(chosen)
        if not isinstance(chosen, list):
            raise ValueError("A scope's choices that are not a list")
        said = enumerated((choice_words(vocabulary, item, context) for item in chosen), context)
        return said or context.labels[WORD_NOTHING]

    return words


def _settings_scope(root: str) -> tuple[Fact, ...]:
    """The 360° scope a setting holds, field by field, read from the scope as a whole."""
    return tuple(
        Fact(
            root,
            label,
            Kind.OWN,
            Show.CHANGED,
            words=_scope_field_words(field, vocabulary),
            reads=(field,),
            nothing=_DEFAULT,
        )
        for field, label, vocabulary in _SCOPE_FIELDS
    )


RELATION_VIEWS: Final[Mapping[str, View]] = {
    "relation_context.refresh": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            _person(f"{_CONTEXT}.name"),
            Fact(
                f"{_CONTEXT}.sections",
                "card.label.sections",
                Kind.CHOICE,
                choices="relations.provider_section",
            ),
        ),
        consequences=(Consequence("card.note.sources_reread"),),
    ),
    "relation_debrief.build": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(_person(f"{_DEBRIEF}.name"), *_scope(f"{_DEBRIEF}.scope")),
        consequences=(
            Consequence("card.note.debrief_rewritten", f"{_DEBRIEF}.force"),
            _WRITING_COUNTS,
        ),
    ),
    "relation_favorite.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            _person(f"{_FAVORITE}.name"),
            Fact(f"{_FAVORITE}.starred", "card.label.favorite", show=Show.ALWAYS),
        ),
        consequences=(
            Consequence(
                "card.note.grouped_names_unstarred",
                f"{_FAVORITE}.starred",
                said_when_false,
                changed_only=True,
            ),
        ),
    ),
    "relation_grouping.update": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(
                f"{_GROUPING}.action",
                "card.label.action",
                Kind.CHOICE,
                choices="relations.grouping",
            ),
            Fact(f"{_GROUPING}.source", "card.label.record", icon=Icons.PERSON),
            Fact(f"{_GROUPING}.target", "card.label.merged_into", icon=Icons.PERSON),
        ),
        hidden={
            f"{_GROUPING}.group": "the group's own key: the names on the card say it",
            f"{_GROUPING}.stored_debriefs": "said by the sentence below",
        },
        consequences=(
            # What stood before goes: the count the regrouping leaves at zero.
            Consequence(
                "card.note.stored_debriefs_deleted",
                f"{_GROUPING}.stored_debriefs",
                said_when_it_is(0),
                changed_only=True,
            ),
        ),
    ),
    "relation_settings.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(
                _DEBRIEF_SWITCH,
                "card.label.daily_debrief",
                show=Show.CHANGED,
                asked=_DEBRIEF_SWITCH,
            ),
            *_settings_scope(_SCOPE),
        ),
        consequences=(
            Consequence("card.note.no_section_selected", f"{_SCOPE}.sections", said_when_empty),
        ),
    ),
}
