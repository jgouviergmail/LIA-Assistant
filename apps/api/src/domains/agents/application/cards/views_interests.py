"""The cards of the interest operations (ADR-410).

An interest is a topic and its category; what LIA learned of the person's
taste for it is two counts of signals, said only when an operation moves them.
A topic can be blocked: removing a blocked one lifts the block, which no row
shows — the card says it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.checks import creates_its_own
from src.domains.agents.application.cards.model import (
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_it_is,
    said_when_positive,
)
from src.domains.agents.application.cards.shared import PERMANENT, export_view
from src.domains.agents.display.icons import Icons

_FAMILY: Final = "interest"

_CREATED: Final = "interest_to_create"
_EDITED: Final = "interest_configuration"
_REMOVED: Final = "interest_to_delete"
_ERASED: Final = "interests_to_delete"
_JUDGED: Final = "interest_feedback"
_WOKEN: Final = "interest_to_reactivate"

#: The interface's own names of the categories and of a feedback (``setting_choices.json``).
_CATEGORIES: Final = "interests.category"
_FEEDBACKS: Final = "interests.feedback"
#: The card's own names of an interest's states.
_STATES: Final = "interest_status"
_BLOCKED: Final = "blocked"


def _asked(request: str | None, name: str) -> str | None:
    """Where the command names what the person asked of one field, if it holds a request."""
    return f"{request}.{name}" if request else None


def _interest(root: str, moving: Show, request: str | None = None) -> tuple[Fact, ...]:
    """What an interest card says of one interest.

    Args:
        root: Path of the object holding the interest's fields.
        moving: When its category is said: always for a topic to create or
            remove, on a change for one that stands.
        request: Path, in the command, of the changes asked of a topic that
            stands: a field the person named is said even when it stays.
    """
    return (
        Fact(f"{root}.topic", "card.label.topic", Kind.BLOCK),
        Fact(
            f"{root}.category",
            "card.label.category",
            Kind.CHOICE,
            moving,
            choices=_CATEGORIES,
            asked=_asked(request, "category"),
        ),
    )


def _signals(root: str, request: str | None = None) -> tuple[Fact, ...]:
    """The two counts of signals, said when an operation moves them or the person names them."""
    return tuple(
        Fact(
            f"{root}.{name}",
            f"card.label.{name}",
            Kind.COUNT,
            Show.CHANGED,
            asked=_asked(request, name),
        )
        for name in ("positive_signals", "negative_signals")
    )


INTEREST_VIEWS: Final[Mapping[str, View]] = {
    "interests.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=_interest(f"{_CREATED}.configuration", Show.ALWAYS),
        consistent=creates_its_own(_CREATED),
    ),
    "interests.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_interest(f"{_EDITED}.configuration", Show.CHANGED, f"{_EDITED}.changes"),
            *_signals(f"{_EDITED}.configuration", f"{_EDITED}.changes"),
        ),
    ),
    "interests.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=_interest(f"{_REMOVED}.configuration", Show.ALWAYS),
        consequences=(
            Consequence(
                "card.note.block_lifted",
                f"{_REMOVED}.expected.status",
                said_when_it_is(_BLOCKED),
                Icons.WARNING,
            ),
        ),
    ),
    "interests.delete_all": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            # The whole count is said even at zero: an erasure of nothing is worth knowing.
            Fact(f"{_ERASED}.selected_count", "card.label.interests"),
            Fact(
                f"{_ERASED}.by_category", "card.label.by_category", Kind.TALLY, choices=_CATEGORIES
            ),
            Fact(f"{_ERASED}.by_status", "card.label.by_status", Kind.TALLY, choices=_STATES),
        ),
        consequences=(
            PERMANENT,
            Consequence(
                "card.note.blocks_lifted",
                f"{_ERASED}.by_status.{_BLOCKED}",
                said_when_positive,
                Icons.WARNING,
            ),
        ),
    ),
    "interests.feedback": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_JUDGED}.configuration.topic", "card.label.topic", Kind.BLOCK),
            Fact(f"{_JUDGED}.feedback", "card.label.feedback", Kind.CHOICE, choices=_FEEDBACKS),
            *_signals(f"{_JUDGED}.configuration"),
            Fact(
                f"{_JUDGED}.expected.status",
                "card.label.status",
                Kind.CHOICE,
                Show.CHANGED,
                choices=_STATES,
            ),
            Fact(f"{_JUDGED}.notification.created_at", "card.label.notification_of", Kind.MOMENT),
        ),
    ),
    "interests.reactivate": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_WOKEN}.configuration.topic", "card.label.topic", Kind.BLOCK),
            Fact(f"{_WOKEN}.status", "card.label.status", Kind.CHOICE, choices=_STATES),
        ),
        hidden={
            f"{_WOKEN}.dormant_since": "bookkeeping the reactivation clears",
            f"{_WOKEN}.last_notified_at": "bookkeeping the reactivation clears",
            f"{_WOKEN}.last_mentioned_at": "set to the moment of the act",
            f"{_WOKEN}.positive_signals": "the signals a reactivated interest restarts with",
            f"{_WOKEN}.negative_signals": "the signals a reactivated interest restarts with",
        },
    ),
    "interests.export": export_view(_FAMILY, "card.label.interests"),
}
