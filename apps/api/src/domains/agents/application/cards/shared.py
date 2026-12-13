"""The cards and the words several families share (ADR-410).

An export of a collection — memories, interests, journal entries — is one
shape: how much leaves, in which format, and where the file arrives. Each
family names what is counted; the rest is declared once. A file's size and a
download that starts in the browser read the same on every card that has one.
"""

from __future__ import annotations

from typing import Final

from src.domains.agents.application.cards.checks import starts_from_nothing
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    View,
)
from src.domains.agents.display.components.base import format_file_size
from src.domains.agents.display.icons import Icons

__all__ = ["DOWNLOAD_STARTS", "PERMANENT", "export_view", "size_words"]

_EXPORTED: Final = "management_export"

#: What an erasure of a whole collection warns of — the interface's own dialog says it too.
PERMANENT: Final = Consequence("card.note.permanent", icon=Icons.WARNING)
#: What a download says: the file arrives in the browser the approval came from.
DOWNLOAD_STARTS: Final = Consequence("card.note.download_starts")


def size_words(value: object, context: CardContext) -> str:
    """A file's size as the chat's own file cards write it (``format_file_size``)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("A file size that is not a whole number of bytes")
    return format_file_size(value)


def export_view(family: str, counted: str) -> View:
    """The card of an export of one collection.

    Args:
        family: The family the collection belongs to.
        counted: Key of the label of what is counted (« Souvenirs »).

    Returns:
        The view: the count (zero included — an empty export is worth knowing),
        the format, and where the file arrives.
    """
    return View(
        nature=Nature.RUN,
        family=family,
        facts=(
            Fact(f"{_EXPORTED}.selected_count", counted),
            Fact(f"{_EXPORTED}.format", "card.label.format", Kind.CHOICE, choices="export_format"),
        ),
        hidden={
            f"{_EXPORTED}.observed_at": "when the count was taken: the approval's own freshness",
        },
        consequences=(DOWNLOAD_STARTS,),
        consistent=starts_from_nothing(_EXPORTED),
    )
