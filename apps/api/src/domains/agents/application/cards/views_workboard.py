"""The cards of the Workboard's operations: a ticket created, changed, commented on, deleted (ADR-410).

A ticket reads in its own form's words and order (« Colonne », « Détenu par »,
« Terminé quand… »). Who holds it is said from the reader's side — « Moi »,
« LIA », the administration, the peer the request names, the person who created
it, or somebody the draft cannot name — and its lane by the name the request
files it under: a category of the account, or one of the board's two built-in
lanes under a word of its own (« Couloir »). An action the ticket waits on is
shown when the change answers or drops it. What no row shows is said: what LIA
may now spend, who is told, who will read a ticket filed in a built-in lane, a
run a deletion may not stop.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.engine import SWITCH_VOCABULARY, choice_words
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    Source,
    View,
    said_when_it_is,
    said_when_positive,
    said_when_set,
    said_when_true,
)
from src.domains.agents.application.cards.shared import PERMANENT
from src.domains.agents.display.plain_text import markdown_to_plain_text

__all__ = [
    "WORKBOARD_VIEWS",
    "created_holder_words",
    "filed_words",
    "follow_words",
    "held_by_words",
    "lane_words",
    "lia_mode_words",
    "previews_words",
    "waiting_action_words",
]

_FAMILY: Final = "ticket"
_LIA: Final = "lia"
#: The holder kind of a ticket filed in a built-in lane (``AssigneeKind.ADMIN``).
_ADMIN: Final = "admin"
#: The interface's words for who holds a ticket (``workboard.party``).
_PARTY: Final = "workboard.party"
#: The interface's words for the lanes that are no category: unfiled, ideas, bugs.
_LANE: Final = "workboard.lane"

_CREATE: Final = "workboard_create"
_CONFIGURED: Final = f"{_CREATE}.configuration"
_UPDATE: Final = "workboard_update"
_TICKET: Final = f"{_UPDATE}.ticket"
_COMMENT: Final = "workboard_comment"
_DELETE: Final = "workboard_delete"


def _record(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError("A ticket's record that is not a record")
    return value


def created_holder_words(value: object, context: CardContext) -> str:
    """Who will hold a ticket being created: its creator — the reader —, LIA, the
    administration (a built-in lane), or a peer."""
    created = _record(value)
    if created.get("assignee_kind") == _LIA:
        return choice_words(_PARTY, "lia", context)
    if created.get("assignee_kind") == _ADMIN:
        return choice_words(_PARTY, _ADMIN, context)
    if created.get("holder_id") is None:
        return choice_words(_PARTY, "me", context)
    name = created.get("holder_name")
    return name if isinstance(name, str) and name else choice_words(_PARTY, "unknown", context)


def held_by_words(value: object, context: CardContext) -> str:
    """Who holds the ticket on one side of a change, said from the reader's side.

    The rows hold ids; the change names the one peer it hands the ticket to. A
    holder neither the reader, LIA, the ticket's creator nor that peer is
    somebody the draft cannot name — the interface's own words for one.
    """
    changed = _record(value)
    ticket = _record(changed.get("ticket"))
    if "assignee_kind" not in ticket:
        return ""  # a side that does not say who holds it
    if ticket["assignee_kind"] == _LIA:
        return choice_words(_PARTY, "lia", context)
    if ticket["assignee_kind"] == _ADMIN:
        # A role, never an account: the row names no holder to compare.
        return choice_words(_PARTY, _ADMIN, context)
    holder = ticket.get("effective_assignee_id")
    if holder is not None and holder == context.reader:
        return choice_words(_PARTY, "me", context)
    if holder == ticket.get("owner_user_id"):
        return context.labels["card.word.ticket_owner"]
    request = _record(changed.get("configuration"))
    name = changed.get("holder_name")
    if holder == request.get("assignee_user_id") and isinstance(name, str) and name:
        return name
    return choice_words(_PARTY, "unknown", context)


def follow_words(value: object, context: CardContext) -> str:
    """Whether the reader is told of the ticket's progress in the chat: their own switch."""
    ticket = _record(value)
    if "follow_owner" not in ticket:
        return ""  # a side that does not say who follows it
    own = ticket.get("owner_user_id") == context.reader
    switch = ticket.get("follow_owner" if own else "follow_assignee")
    if not isinstance(switch, bool):
        raise ValueError("A follow switch that is not a switch")
    return choice_words(SWITCH_VOCABULARY, switch, context)


def lia_mode_words(value: object, context: CardContext) -> str:
    """How LIA runs a ticket created for it; nothing for one a person holds."""
    created = _record(value)
    if created.get("assignee_kind") != _LIA:
        return ""
    return choice_words(
        "execution_mode", _record(created.get("configuration")).get("execution_mode"), context
    )


def filed_words(value: object, context: CardContext) -> str:
    """The lane a change files the ticket under, as the request names it; nothing otherwise.

    Raises:
        ValueError: The request files it under a lane whose name the draft lacks.
    """
    selection = _record(value)
    request = _record(selection.get("request"))
    moved = request.get("move")
    drop = moved if isinstance(moved, Mapping) else {}
    if request.get("category_id") is not None or drop.get("category_id") is not None:
        name = selection.get("category_name")
        if not isinstance(name, str) or not name:
            raise ValueError("A lane the draft does not name")
        return name
    if request.get("clear_category") is True or drop.get("clear_category") is True:
        return choice_words(_LANE, "unfiled", context)
    return ""


def lane_words(value: object, context: CardContext) -> str:
    """The built-in lane a change files the ticket in, as the request names it; nothing otherwise."""
    request = _record(_record(value).get("request"))
    moved = request.get("move")
    drop = moved if isinstance(moved, Mapping) else {}
    lane = request.get("feedback_lane") or drop.get("feedback_lane")
    return choice_words(_LANE, lane, context) if lane else ""


def previews_words(value: object, context: CardContext) -> str:
    """Pending actions as their previews read, through the one flattening door."""
    if not isinstance(value, list) or not all(isinstance(text, str) for text in value):
        raise ValueError("Previews that are not a list of texts")
    return "\n\n".join(markdown_to_plain_text(text) for text in value)


def waiting_action_words(value: object, context: CardContext) -> str:
    """The action the ticket waits on, when the change answers or drops it; nothing otherwise."""
    selection = _record(value)
    dropped = selection.get("pending_before") is True and selection.get("pending_after") is not True
    if selection.get("answer") is None and not dropped:
        return ""
    return previews_words(selection.get("pending_preview"), context)


def _dropped_unanswered(held: bool, value: object) -> bool:
    """An action the change drops without answering it: the answer says the others."""
    return (
        isinstance(value, Mapping)
        and value.get("pending_action_discarded") is True
        and value.get("answer") is None
    )


def _words(base: str, show: Show) -> tuple[Fact, ...]:
    """What the ticket says, then its contract, then how urgent it is."""
    return (
        Fact(f"{base}.title", "card.label.title"),
        Fact(f"{base}.description", "card.label.description", Kind.BLOCK, show),
        Fact(f"{base}.done_when", "card.label.done_when", Kind.BLOCK, show),
        Fact(f"{base}.close_when_met", "card.label.close_when_met", Kind.OPTION, show),
        Fact(f"{base}.priority", "card.label.priority", Kind.CHOICE, show, "workboard.priority"),
    )


def _column(base: str, show: Show) -> Fact:
    return Fact(f"{base}.status", "card.label.column", Kind.CHOICE, show, "workboard.status")


def _dates(base: str, show: Show) -> tuple[Fact, ...]:
    return (
        Fact(f"{base}.start_at", "card.label.start", Kind.MOMENT, show),
        Fact(f"{base}.due_at", "card.label.due", Kind.MOMENT, show),
    )


WORKBOARD_VIEWS: Final[Mapping[str, View]] = {
    "workboard_ticket.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=(
            *_words(_CONFIGURED, Show.ALWAYS),
            Fact(f"{_CREATE}.category_name", "card.label.category"),
            Fact(
                f"{_CONFIGURED}.feedback_lane",
                "card.label.feedback_lane",
                Kind.CHOICE,
                choices=_LANE,
            ),
            _column(_CONFIGURED, Show.ALWAYS),
            Fact(
                _CREATE,
                "card.label.holder",
                Kind.OWN,
                words=created_holder_words,
                reads=("assignee_kind", "holder_id", "holder_name"),
            ),
            Fact(f"{_CREATE}.parent_title", "card.label.parent_ticket"),
            Fact(f"{_CREATE}.comes_after", "card.label.comes_after"),
            *_dates(_CONFIGURED, Show.ALWAYS),
            Fact(
                _CREATE,
                "card.label.execution_mode",
                Kind.OWN,
                words=lia_mode_words,
                reads=("assignee_kind", "configuration.execution_mode"),
            ),
            Fact(f"{_CONFIGURED}.follow", "card.label.follow_in_chat", Kind.OPTION),
        ),
        consequences=(
            Consequence(
                "card.note.lia_may_run_ticket", f"{_CREATE}.lia_may_run_later", said_when_true
            ),
            Consequence(
                "card.note.administrators_read_ticket",
                f"{_CONFIGURED}.feedback_lane",
                said_when_set,
            ),
        ),
    ),
    "workboard_ticket.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_words(_TICKET, Show.CHANGED),
            Fact(
                _UPDATE, "card.label.category", Kind.OWN, words=filed_words, source=Source.COMMAND
            ),
            Fact(
                _UPDATE,
                "card.label.feedback_lane",
                Kind.OWN,
                words=lane_words,
                source=Source.COMMAND,
            ),
            _column(_TICKET, Show.CHANGED),
            Fact(
                _UPDATE,
                "card.label.holder",
                Kind.OWN,
                Show.CHANGED,
                words=held_by_words,
                reads=(
                    "ticket.assignee_kind",
                    "ticket.assignee_user_id",
                    "ticket.effective_assignee_id",
                ),
            ),
            Fact(f"{_UPDATE}.comes_after", "card.label.comes_after", show=Show.CHANGED),
            *_dates(_TICKET, Show.CHANGED),
            Fact(
                f"{_TICKET}.execution_mode",
                "card.label.execution_mode",
                Kind.CHOICE,
                Show.CHANGED,
                "execution_mode",
            ),
            Fact(
                _TICKET,
                "card.label.follow_in_chat",
                Kind.OWN,
                Show.CHANGED,
                words=follow_words,
                reads=("follow_owner", "follow_assignee"),
            ),
            Fact(f"{_UPDATE}.answer", "card.label.answer", Kind.CHOICE, choices="ticket_answer"),
            Fact(f"{_UPDATE}.answer_note", "card.label.answer_note", Kind.BLOCK),
            Fact(
                _UPDATE,
                "card.label.pending_action",
                Kind.OWN,
                words=waiting_action_words,
                source=Source.COMMAND,
            ),
        ),
        hidden={
            f"{_TICKET}.position": "its place in its column: the board shows it",
            f"{_TICKET}.contract_verdict": "the last check, which putting the ticket back to work clears",
            f"{_TICKET}.category_id": "its lane, named by the category row as the request files it",
            f"{_TICKET}.feedback_lane": "its built-in lane, named by the lane row — or by the category row that takes it out — as the request files it",
            f"{_UPDATE}.lia_may_run_later": "said by the note on what LIA may now spend",
            f"{_UPDATE}.pending_action_present": "said by the answer, or the note on a dropped action",
            f"{_UPDATE}.pending_action_approved": "said by the answer row",
            f"{_UPDATE}.pending_action_discarded": "said by the answer, or the note on a dropped action",
        },
        consequences=(
            Consequence(
                "card.note.lia_may_run_ticket",
                f"{_TICKET}.assignee_kind",
                said_when_it_is(_LIA),
                changed_only=True,
            ),
            # Said when the administration BECOMES the holder: the ticket enters
            # a built-in lane. From one such lane to the other, nothing new.
            Consequence(
                "card.note.administrators_read_ticket",
                f"{_TICKET}.assignee_kind",
                said_when_it_is(_ADMIN),
                changed_only=True,
            ),
            Consequence("card.note.ticket_runs_now", f"{_UPDATE}.run_requested", said_when_true),
            Consequence(
                "card.note.holder_notified",
                f"{_TICKET}.assignee_user_id",
                said_when_set,
                changed_only=True,
            ),
            Consequence("card.note.pending_action_dropped", _UPDATE, _dropped_unanswered),
        ),
    ),
    "workboard_ticket.comment": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            Fact(f"{_COMMENT}.title", "card.label.ticket"),
            Fact(f"{_COMMENT}.body", "card.label.comment", Kind.BLOCK),
            Fact(f"{_COMMENT}.answer", "card.label.answer", Kind.CHOICE, choices="ticket_answer"),
            Fact(
                f"{_COMMENT}.pending_preview",
                "card.label.pending_action",
                Kind.OWN,
                words=previews_words,
            ),
            Fact(
                f"{_COMMENT}.resulting_status",
                "card.label.column",
                Kind.CHOICE,
                Show.CHANGED,
                "workboard.status",
            ),
        ),
        hidden={
            f"{_COMMENT}.lia_may_run_later": "said by the note on LIA picking it up again",
            f"{_COMMENT}.pending_action_approved": "said by the answer row",
        },
        consequences=(
            Consequence(
                "card.note.lia_resumes_ticket", f"{_COMMENT}.lia_may_run_later", said_when_true
            ),
        ),
    ),
    "workboard_ticket.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            Fact(f"{_DELETE}.items[*].title", "card.label.tickets"),
            Fact(f"{_DELETE}.comments", "card.label.comments", Kind.COUNT),
            Fact(f"{_DELETE}.pending_actions", "card.label.pending_actions", Kind.COUNT),
            Fact(f"{_DELETE}.active_runs", "card.label.active_runs", Kind.COUNT),
        ),
        consequences=(
            PERMANENT,
            Consequence(
                "card.note.running_not_stopped", f"{_DELETE}.active_runs", said_when_positive
            ),
        ),
    ),
}
