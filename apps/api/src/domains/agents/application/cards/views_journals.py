"""The cards of the journal operations (ADR-410).

A journal entry is a title, a text, and how it is filed (a theme, a mood, a few
keywords). An update names the entry and says what the person changed — never
the counters the service renews with a new revision. Two acts call a model and
may rewrite the journal: the card of each says so, and what the person wrote is
read in the command itself, never through the scaffolding it is stored with.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.checks import creates_its_own
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    Source,
    View,
    said_when_named,
    said_when_nothing,
)
from src.domains.agents.application.cards.shared import PERMANENT, export_view
from src.domains.agents.display.icons import Icons
from src.domains.journals.preference_commands import JOURNAL_PORTRAIT_SETTING_FIELDS

_FAMILY: Final = "journal"

_CREATED: Final = "journal_entry_to_create"
_EDITED: Final = "journal_entry"
#: Where the command of an update holds what the person asked of the entry.
_REQUESTED: Final = "journal_configuration.changes"
_REMOVED: Final = "journal_entries_to_delete"
_CORRECTED: Final = "journal_feedback"
_CONSOLIDATED: Final = "journal_consolidation"

#: The interface's own names of the themes and moods (``setting_choices.json``).
_THEMES: Final = "journals.theme"
_MOODS: Final = "journals.mood"

#: Whether a consolidation also reads the conversations: the setting's own label.
_WITH_HISTORY: Final = "journal_consolidation_with_history"

#: What a consolidation may do to the journal, and that it is paid for.
_A_MODEL_REWRITES: Final = (
    Consequence("card.note.consolidation_rewrites", icon=Icons.WARNING),
    Consequence("card.note.counts_in_usage"),
)
#: The settings the portrait is built on: the service marks it stale when one CHANGES.
_PORTRAIT_RESTS_ON: Final = tuple(sorted(JOURNAL_PORTRAIT_SETTING_FIELDS))


def _whole_journal(scope: object, context: CardContext) -> str:
    """How many entries go when the removal names no single one; nothing otherwise."""
    if not isinstance(scope, Mapping):
        raise ValueError("A journal removal with no scope")
    if scope.get("entry") is not None:
        return ""  # one entry: its own rows name it
    return f"{scope['entries']}"


JOURNAL_VIEWS: Final[Mapping[str, View]] = {
    "journal_entries.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_CREATED}.configuration.title", "card.label.title"),
            Fact(f"{_CREATED}.configuration.content", "card.label.content", Kind.BLOCK),
            Fact(
                f"{_CREATED}.configuration.theme", "card.label.theme", Kind.CHOICE, choices=_THEMES
            ),
            Fact(f"{_CREATED}.configuration.mood", "card.label.mood", Kind.CHOICE, choices=_MOODS),
            Fact(f"{_CREATED}.configuration.search_hints", "card.label.keywords"),
        ),
        consistent=creates_its_own(_CREATED),
    ),
    "journal_entries.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        # A field the person named is said even when the service keeps it: a
        # confidence asked « high » may be capped by the entry's evidence.
        facts=(
            Fact(f"{_EDITED}.title", "card.label.title"),
            Fact(
                f"{_EDITED}.content",
                "card.label.content",
                Kind.BLOCK,
                Show.CHANGED,
                asked=f"{_REQUESTED}.content",
            ),
            Fact(
                f"{_EDITED}.mood",
                "card.label.mood",
                Kind.CHOICE,
                Show.CHANGED,
                choices=_MOODS,
                asked=f"{_REQUESTED}.mood",
            ),
            Fact(
                f"{_EDITED}.search_hints",
                "card.label.keywords",
                show=Show.CHANGED,
                asked=f"{_REQUESTED}.search_hints",
            ),
            Fact(
                f"{_EDITED}.confidence",
                "card.label.confidence",
                Kind.CHOICE,
                Show.CHANGED,
                choices="journals.confidence",
                asked=f"{_REQUESTED}.confidence",
            ),
            Fact(
                f"{_EDITED}.level",
                "card.label.level",
                show=Show.CHANGED,
                asked=f"{_REQUESTED}.level",
            ),
        ),
        hidden={
            f"{_EDITED}.char_count": "the length of the text the card shows",
            f"{_EDITED}.revision": "the entry's version counter, renewed by the change",
            f"{_EDITED}.evidence_count": "evidence the service counts again for a new revision",
            f"{_EDITED}.contradiction_count": (
                "evidence the service counts again for a new revision"
            ),
        },
    ),
    "journal_entries.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_REMOVED}.entry.title", "card.label.title"),
            Fact(f"{_REMOVED}.entry.theme", "card.label.theme", Kind.CHOICE, choices=_THEMES),
            Fact(_REMOVED, "card.label.entries", Kind.OWN, words=_whole_journal),
        ),
        consequences=(
            Consequence(PERMANENT.label, f"{_REMOVED}.entry", said_when_nothing, PERMANENT.icon),
        ),
    ),
    "journal_portrait.feedback": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(
                f"{_CORRECTED}.request.highlighted_section",
                "card.label.portrait_passage",
                Kind.BLOCK,
                source=Source.COMMAND,
            ),
            Fact(
                f"{_CORRECTED}.request.comment",
                "card.label.correction",
                Kind.BLOCK,
                source=Source.COMMAND,
            ),
            Fact(
                f"{_CORRECTED}.configuration.{_WITH_HISTORY}",
                f"application_field_{_WITH_HISTORY}",
            ),
        ),
        consequences=_A_MODEL_REWRITES,
    ),
    "journals.consolidate": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            Fact(f"{_CONSOLIDATED}.owned_entries", "card.label.entries"),
            Fact(
                f"{_CONSOLIDATED}.configuration.{_WITH_HISTORY}",
                f"application_field_{_WITH_HISTORY}",
            ),
        ),
        consequences=_A_MODEL_REWRITES,
        returned=(
            Fact("journal_consolidation.actions_applied", "card.label.journal_changes", Kind.COUNT),
        ),
    ),
    "journal_settings.update": View(
        nature=Nature.UPDATE,
        family="settings",
        flat=True,
        consequences=tuple(
            Consequence("card.note.portrait_outdated", setting, said_when_named, changed_only=True)
            for setting in _PORTRAIT_RESTS_ON
        ),
    ),
    "journals.export": export_view(_FAMILY, "card.label.entries"),
}
