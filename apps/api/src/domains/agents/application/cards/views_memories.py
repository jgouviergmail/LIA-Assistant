"""The cards of the memory operations (ADR-410).

A memory is what LIA remembers, in the person's words, and how it is filed: a
category, sometimes the topic that recalls it and a nuance of use. Its two
weights are said only when they are set — a zero is no information. An export
and an import say what leaves or comes, in counts.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.checks import agrees_with_its_snapshot, creates_its_own
from src.domains.agents.application.cards.model import (
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_false,
    said_when_positive,
)
from src.domains.agents.application.cards.shared import PERMANENT, export_view
from src.domains.agents.display.icons import Icons

_FAMILY: Final = "memory"

_CREATED: Final = "memory_to_create"
_EDITED: Final = "memory_configuration"
_REMOVED: Final = "memory_to_delete"
_ERASED: Final = "memories_to_delete"
_PINNED: Final = "memory_pin"
_IMPORTED: Final = "memories_import"

#: The interface's own names of the categories (``setting_choices.json``).
_CATEGORIES: Final = "memories.category"


def _memory(root: str, filing: Show, request: str | None = None) -> tuple[Fact, ...]:
    """What a memory card says of one memory.

    Args:
        root: Path of the object holding the memory's fields.
        filing: When how it is filed is said: always for a memory to create,
            on a change for a memory that already stands.
        request: Path, in the command, of the changes asked of a memory that
            stands: a field the person named is said even when it stays.
    """

    def asked(name: str) -> str | None:
        return f"{request}.{name}" if request else None

    return (
        Fact(f"{root}.content", "card.label.memory", Kind.BLOCK),
        Fact(
            f"{root}.category",
            "card.label.category",
            Kind.CHOICE,
            filing,
            choices=_CATEGORIES,
            asked=asked("category"),
        ),
        Fact(
            f"{root}.trigger_topic",
            "card.label.trigger_topic",
            show=filing,
            asked=asked("trigger_topic"),
        ),
        Fact(
            f"{root}.usage_nuance",
            "card.label.usage_nuance",
            Kind.BLOCK,
            filing,
            asked=asked("usage_nuance"),
        ),
        Fact(
            f"{root}.importance",
            "card.label.importance",
            Kind.COUNT,
            filing,
            asked=asked("importance"),
        ),
        Fact(
            f"{root}.emotional_weight",
            "card.label.emotional_weight",
            Kind.COUNT,
            filing,
            asked=asked("emotional_weight"),
        ),
    )


MEMORY_VIEWS: Final[Mapping[str, View]] = {
    "memories.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=_memory(f"{_CREATED}.configuration", Show.ALWAYS),
        hidden={
            f"{_CREATED}.pinned": (
                "a constant of every creation (PINNED_AT_CREATION): nothing chosen here"
            ),
        },
        consistent=creates_its_own(_CREATED),
    ),
    "memories.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=_memory(f"{_EDITED}.configuration", Show.CHANGED, f"{_EDITED}.changes"),
    ),
    "memories.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_REMOVED}.content", "card.label.memory", Kind.BLOCK),
            Fact(f"{_REMOVED}.category", "card.label.category", Kind.CHOICE, choices=_CATEGORIES),
        ),
        consequences=(
            Consequence(
                "card.note.pinned_memory_removed", f"{_REMOVED}.pinned", icon=Icons.WARNING
            ),
        ),
    ),
    "memories.delete_all": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            # The whole count is said even at zero: an erasure of nothing is worth knowing.
            Fact(f"{_ERASED}.selected_count", "card.label.memories"),
            Fact(
                f"{_ERASED}.by_category", "card.label.by_category", Kind.TALLY, choices=_CATEGORIES
            ),
            Fact(f"{_ERASED}.preserved_count", "card.label.pinned_kept", Kind.COUNT),
            Fact(f"{_ERASED}.pinned_count", "card.label.pinned_removed", Kind.COUNT),
        ),
        consequences=(PERMANENT,),
    ),
    "memories.pin": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_PINNED}.expected.content", "card.label.memory", Kind.BLOCK),
            Fact(f"{_PINNED}.pinned", "card.label.pinning", Kind.CHOICE, choices="pin"),
        ),
        consequences=(
            Consequence("card.note.pinned_protected", f"{_PINNED}.pinned"),
            Consequence("card.note.unpinned_may_fade", f"{_PINNED}.pinned", said_when_false),
        ),
        consistent=agrees_with_its_snapshot(_PINNED, "pinned"),
    ),
    "memories.export": export_view(_FAMILY, "card.label.memories"),
    "memories.import": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_IMPORTED}.file_name", "card.label.file", icon=Icons.FILE),
            # Said even at zero: a file that brings nothing new is worth knowing.
            Fact(f"{_IMPORTED}.memories_to_create", "card.label.new_memories"),
            Fact(f"{_IMPORTED}.already_present", "card.label.already_present", Kind.COUNT),
            Fact(f"{_IMPORTED}.duplicates", "card.label.file_duplicates", Kind.COUNT),
            Fact(f"{_IMPORTED}.invalid", "card.label.refused_entries", Kind.COUNT),
        ),
        # A vector per memory created: a cost that grows with the file.
        consequences=(
            Consequence(
                "card.note.vectors_count_in_usage",
                f"{_IMPORTED}.memories_to_create",
                said_when_positive,
            ),
        ),
    ),
}
