"""The cards of the reminder operations (ADR-410).

A reminder is three things a person reads: its words, its rhythm when it
repeats, and the next moment it rings. The rhythm is a WALL time kept in the
reminder's own zone, so that zone is named beside it whenever the card is read
from another one; the next moment is an instant, said in the reader's zone.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.model import (
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_for_a_series,
)
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.display.icons import Icons

_FAMILY: Final = "reminder"

_CREATED: Final = "reminder_to_create"
_EDITED: Final = "reminder_configuration"
_REMOVED: Final = "reminder_to_delete"

#: What an update's two sides must share: the stored reminder the server
#: compares against, the request itself and the zone it was said in.
_SHARED_BY_BOTH_SIDES: Final = ("expected", "changes", "requested_timezone")


def _facts(words: str, schedule: str) -> tuple[Fact, ...]:
    """What every reminder card says: the words, the rhythm, the next moment.

    Args:
        words: Path of the reminder's content.
        schedule: Path of the object holding ``recurrence``, ``trigger_at``
            and ``user_timezone``.
    """
    return (
        Fact(words, "card.label.reminder", Kind.BLOCK),
        Fact(
            f"{schedule}.recurrence",
            "card.label.repeat",
            Kind.RECURRENCE,
            zone=f"{schedule}.user_timezone",
        ),
        Fact(f"{schedule}.trigger_at", "card.label.next_reminder", Kind.MOMENT),
    )


def _creates_its_own_reminder(draft: ApplicationActionDraftContent) -> bool:
    """Nothing stood before, and the reminder carries the command's own identity."""
    created = draft.after.get(_CREATED)
    return (
        draft.before == {_CREATED: None}
        and isinstance(created, dict)
        and created.get("id") == str(draft.command_id)
    )


def _edits_one_stored_reminder(draft: ApplicationActionDraftContent) -> bool:
    """Both sides carry the same stored reminder and the same request."""
    before, after = draft.before.get(_EDITED), draft.after.get(_EDITED)
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    return all(before.get(key) == after.get(key) for key in _SHARED_BY_BOTH_SIDES)


REMINDER_VIEWS: Final[Mapping[str, View]] = {
    "reminder.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=_facts(f"{_CREATED}.configuration.content", _CREATED),
        hidden={
            f"{_CREATED}.configuration.original_message": (
                "the person's own request, already in the conversation above the card"
            ),
            f"{_CREATED}.configuration.trigger_at": (
                "the instant as asked; the card says the one it resolved to"
            ),
            f"{_CREATED}.configuration.recurrence": (
                "the rhythm as asked; the card says the one it resolved to"
            ),
        },
        consistent=_creates_its_own_reminder,
    ),
    "reminder.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_facts(f"{_EDITED}.configuration.content", f"{_EDITED}.configuration"),
            Fact(
                f"{_EDITED}.configuration.user_timezone",
                "card.label.timezone",
                show=Show.CHANGED,
                icon=Icons.PUBLIC,
            ),
        ),
        # Nothing to hide: what is not a row is shared by both sides, which the
        # check below holds — the stored reminder, the request, its zone.
        consistent=_edits_one_stored_reminder,
    ),
    "reminder.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=_facts(f"{_REMOVED}.content", _REMOVED),
        consequences=(
            Consequence("card.note.series_removed", f"{_REMOVED}.recurrence", said_for_a_series),
        ),
    ),
}
