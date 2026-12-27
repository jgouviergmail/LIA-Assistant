"""Who hears about a ticket, and what they are told (ADR-276).

Two decisions live here and NOTHING else: this module opens no connection,
sends nothing and imports no dispatcher. That is not tidiness — ``agents``
imports ``workboard`` from lot 3 on, and the notification dispatcher imports
``agents``, so a domain module that reached for it would close a runtime cycle
(the coupling ratchet counts local imports too, so hiding it in a function
would only hide the edge). The sending goes through
``domains/shared/proactive_sink``; this module says WHAT is sent and to whom.

The rules, and why each one is the way it is:

- **following is per ticket and OFF by default** (D6, the owner's arbitration).
  A board of forty tickets that each announced themselves would train the
  person to ignore the chat, which is the opposite of the feature.
- **« it is waiting for you » answers to the flag too**, and to the HOLDER's
  side of it alone. It did not until 2026-09-09 (D6): a question was held to be
  too important to silence, on the argument that a question nobody hears is a
  ticket that never moves again. Three later lots removed that premise — the
  board draws « À confirmer » as soon as it holds a ticket, the hub badge counts
  what waits on the person, and the heartbeat raises a ticket stopped for longer
  than ``WORKBOARD_NUDGE_WAITING_HOURS`` WITHOUT reading the flag. What was left
  was a chat sentence contradicting the flag's own promise (« LIA travaille en
  silence »), on a flag that is OFF by default. The flag now means what it says,
  and a blocked ticket is still found three other ways (D59).
- **nobody is told what they just did themselves.** The actor is excluded, so
  a peer moving a ticket notifies the owner and not themselves.
- **an assignee is a PERSON, never « LIA »**: a ticket LIA holds has no second
  human side, and the owner is its only reader.
- **« it was handed to you » ignores the flag too**, for the reason the flag
  cannot cover: nobody subscribes to a ticket they do not yet know they hold.
- **the administration is a holder with several readers** (2026-12-24). A ticket
  filed in a built-in lane is handed to the administration: every administrator
  is told, flag or not, like any new holder. From then on what one side does —
  a column change, a comment — reaches the other side when it follows the
  ticket: the author by ``follow_owner``, the administrators by
  ``follow_assignee``, the one flag the administration has. Both are on from
  the moment the ticket is filed there, and each side switches its own off.
  These two events are said of no other ticket: a person's act on a ticket
  shared with a connection notifies nobody, as before. The administrators are
  HANDED to this module by its caller — it still opens no connection.
- **another account's words are quoted, never drawn** (ADR-316). A notification
  lands in a bubble that renders Markdown: the title of a ticket the reader did
  not write, and a comment, go through ``markdown_literal``.
- **an administrator is shown another account's words, their assistant is not**
  (owner, 2026-12-22). A notice is archived in the reader's conversation, where the
  next turn, the heartbeat, the radio, a call and the journal read what LIA said:
  told to an administrator about a ticket they did not write, it declares itself a
  notice of the administration (those readers leave it out) and carries what a
  model reads in its place — the fact, the ticket's id, its lane
  (:func:`told_as_an_administrator`). The author's own conversation keeps both
  their ticket and what they were answered.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import Enum
from functools import lru_cache
from typing import TYPE_CHECKING, Any
from uuid import UUID

from src.core.config import settings
from src.core.constants import WORKBOARD_NOTIFICATION_EXCERPT_MAX_CHARS
from src.core.field_names import FIELD_ADMINISTRATION_NOTICE
from src.core.i18n_proactive import ProactiveMessages
from src.core.i18n_workboard import WorkboardMessages
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.shared.markdown_literal import markdown_literal
from src.domains.shared.proactive_sink import NotificationAuthorship
from src.domains.workboard.constants import (
    RUN_ID_TICKET_COMMENT_PREFIX,
    RUN_ID_TICKET_EVENT_PREFIX,
    AssigneeKind,
)
from src.infrastructure.llm.message_view import MODEL_VIEW_KEY, MODEL_VIEW_VERSION

if TYPE_CHECKING:
    from src.domains.workboard.models import WorkboardTicket


class WorkboardEvent(str, Enum):
    """What a ticket notification is about.

    A bounded vocabulary: the value chooses the sentence, travels into the
    notification metadata, names the occurrence the registers file and labels
    the delivery counter — a free string here would be a sentence nobody wrote
    and a series nobody bounded.
    """

    RUN_STARTED = "run_started"
    RUN_FINISHED = "run_finished"
    RUN_FAILED = "run_failed"
    WAITING = "waiting"
    #: LIA prepared an action it may not perform alone; the person confirms it
    #: on the ticket (lot 7). A question, like ``waiting`` — never progress.
    CONFIRMING = "confirming"
    ASSIGNED = "assigned"
    #: A person moved a ticket THE ADMINISTRATION HOLDS to another column, or
    #: commented on it (2026-12-24) — told to the other side when it follows.
    STATUS_CHANGED = "status_changed"
    COMMENTED = "commented"


#: Events about LIA's own progress, offered to whichever SIDE subscribed.
FOLLOW_GATED: frozenset[WorkboardEvent] = frozenset(
    {WorkboardEvent.RUN_STARTED, WorkboardEvent.RUN_FINISHED, WorkboardEvent.RUN_FAILED}
)

#: Events that are a QUESTION to the account the run belongs to. Only the
#: holder can answer, so nobody else is offered it — and they are offered it
#: only while they follow the ticket (D59). ``assigned`` is the one event no
#: flag can gate: nobody subscribes to a ticket they do not yet know they hold.
STOPPED_ON_THE_HOLDER: frozenset[WorkboardEvent] = frozenset(
    {WorkboardEvent.WAITING, WorkboardEvent.CONFIRMING}
)

#: What a PERSON did to a ticket the administration holds, offered to the side
#: that did not do it, when that side follows the ticket.
ACTS_ON_A_LANE_TICKET: frozenset[WorkboardEvent] = frozenset(
    {WorkboardEvent.STATUS_CHANGED, WorkboardEvent.COMMENTED}
)

#: The sentence a hand-over to the administration is told with (``i18n_proactive``).
_HANDED_TO_THE_ADMINISTRATION = "assigned_to_administration"


def _human_assignee(ticket: WorkboardTicket) -> UUID | None:
    """The OTHER person holding this ticket, when there is one.

    Returns:
        The assignee's account id, or None when the owner holds it themselves
        or when LIA does.
    """
    if ticket.assignee_kind != AssigneeKind.HUMAN.value:
        return None
    if ticket.assignee_user_id is None or ticket.assignee_user_id == ticket.owner_user_id:
        return None
    return ticket.assignee_user_id


def event_run_id(event_id: UUID) -> str:
    """The run id of a notification no run caused: the ticket event behind it.

    A handover is announced by the service, in the person's own request,
    so there is no sweep to file the register row under. The ASSIGNED event
    is the act itself — a durable row anyone can join — and each handover
    is a new event, so a second one is never a replay of the first.

    Args:
        event_id: The ticket event's id.

    Returns:
        The run id to hand the seam.
    """
    return f"{RUN_ID_TICKET_EVENT_PREFIX}{event_id}"


def comment_run_id(comment_id: UUID) -> str:
    """The run id of a notification about a comment: the comment itself.

    A comment is a row of its own and no ticket event; like the event behind a
    handover it is durable, and a second comment is never a replay of the first.

    Args:
        comment_id: The comment's id.

    Returns:
        The run id to hand the seam.
    """
    return f"{RUN_ID_TICKET_COMMENT_PREFIX}{comment_id}"


def notification_source(event: WorkboardEvent) -> NotificationAuthorship:
    """Who set a notification in motion, as the registers file it.

    Args:
        event: What happened.

    Returns:
        ``scheduled`` when a follow flag gates it: the flag is the recipient's
        side's to switch — on by their choice, or by the rule that turns it on
        when a ticket enters a built-in lane — so what it lets through is their
        standing instruction, deferred. ``proactive`` when no flag gates it (a
        ticket handed to somebody is told unasked).
    """
    return "proactive" if event is WorkboardEvent.ASSIGNED else "scheduled"


def _unique(chosen: Sequence[UUID], actor_user_id: UUID | None) -> tuple[UUID, ...]:
    """The accounts to tell, each once, in the order chosen, the actor apart."""
    return tuple(account for account in dict.fromkeys(chosen) if account != actor_user_id)


def recipients_for(
    event: WorkboardEvent,
    ticket: WorkboardTicket,
    *,
    actor_user_id: UUID | None = None,
    administrators: Sequence[UUID] = (),
) -> tuple[UUID, ...]:
    """Who is told about this event on this ticket.

    Args:
        event: What happened.
        ticket: The ticket it happened to.
        actor_user_id: The account that caused it, when a person did. Excluded
            from the result: nobody needs to be told what they just did.
        administrators: The accounts that administer the instance right now,
            read by the caller. They are somebody only for a ticket the
            administration holds.

    Returns:
        The accounts to notify, owner first, without duplicates.
    """
    if ticket.assignee_kind == AssigneeKind.ADMIN.value:
        # The kind is read FIRST: the NULL assignee of such a ticket is not «
        # the owner holds it », and every rule below reads that NULL.
        return _for_the_administrations_ticket(event, ticket, actor_user_id, administrators)
    if event in STOPPED_ON_THE_HOLDER:
        return _the_holder_who_follows(ticket)
    if event is WorkboardEvent.ASSIGNED:
        return _the_new_holder(ticket, actor_user_id)
    if event in FOLLOW_GATED:
        return _whoever_follows(ticket, actor_user_id)
    # What a person does to a ticket is told for the administration's alone.
    return ()


def _the_holder_who_follows(ticket: WorkboardTicket) -> tuple[UUID, ...]:
    """Who is asked the question a run stopped on.

    The run executes on the holder's account, and the holder is the only one
    who can answer it — so the OTHER side is never offered it, even
    subscribed. Their own flag decides whether it reaches the chat at all
    (D59); the board, the hub badge and the heartbeat carry it either way.

    Args:
        ticket: The ticket the run stopped on.

    Returns:
        The holder, while they follow the ticket; nobody otherwise.
    """
    holder = ticket.effective_assignee_id
    follows = ticket.follow_owner if holder == ticket.owner_user_id else ticket.follow_assignee
    return (holder,) if follows else ()


def _the_new_holder(ticket: WorkboardTicket, actor_user_id: UUID | None) -> tuple[UUID, ...]:
    """Who is told a ticket was handed over.

    Nobody can follow a ticket they do not know they hold, so this one ignores
    the flag — and it goes to the NEW holder alone: the person who handed it
    over already knows.

    Args:
        ticket: The ticket, as handed over.
        actor_user_id: The account that handed it over.

    Returns:
        The other person now holding it; nobody when the owner or LIA does, or
        when the holder took it themselves.
    """
    assignee = _human_assignee(ticket)
    if assignee is None or assignee == actor_user_id:
        return ()
    return (assignee,)


def _whoever_follows(ticket: WorkboardTicket, actor_user_id: UUID | None) -> tuple[UUID, ...]:
    """Who is told what a run did to a ticket: each side that follows it.

    Args:
        ticket: The ticket.
        actor_user_id: The account that caused the event, when a person did.

    Returns:
        The owner then the other person holding it, each only while they
        follow the ticket, the actor apart.
    """
    assignee = _human_assignee(ticket)
    chosen: list[UUID] = [ticket.owner_user_id] if ticket.follow_owner else []
    if ticket.follow_assignee and assignee is not None:
        chosen.append(assignee)
    return _unique(chosen, actor_user_id)


def _for_the_administrations_ticket(
    event: WorkboardEvent,
    ticket: WorkboardTicket,
    actor_user_id: UUID | None,
    administrators: Sequence[UUID],
) -> tuple[UUID, ...]:
    """Who is told about a ticket the administration holds.

    Args:
        event: What happened.
        ticket: The ticket, held by the administration.
        actor_user_id: The account that caused it.
        administrators: The accounts that administer the instance right now.

    Returns:
        The accounts to notify, the author first, each once.
    """
    if event is WorkboardEvent.ASSIGNED:
        # Handed to the administration: every administrator, flag or not.
        return _unique(administrators, actor_user_id)
    if event in ACTS_ON_A_LANE_TICKET:
        chosen: list[UUID] = [ticket.owner_user_id] if ticket.follow_owner else []
        if ticket.follow_assignee:
            chosen.extend(administrators)
        return _unique(chosen, actor_user_id)
    # A run's events: LIA never runs such a ticket, so nobody is told of one.
    return ()


def board_url() -> str:
    """Where the board lives, on this deployment.

    Here rather than at each caller: the runner and the service both put this
    link in a notification, and two builders would eventually name two
    different boards.
    """
    return f"{settings.frontend_url.rstrip('/')}/dashboard/workboard"


def ticket_url(ticket: WorkboardTicket) -> str:
    """Where one ticket lives, on this deployment.

    Args:
        ticket: The ticket.

    Returns:
        Its absolute URL.
    """
    return f"{board_url()}/{ticket.id}"


def intent_url(ticket: WorkboardTicket, language: str) -> str:
    """The chat link that finishes a run this ticket stopped (ADR-173).

    The sentence is the PERSON's own instruction to their assistant, in an
    ATTENDED turn — so the confirmation the sweep could not obtain is asked for
    properly, as a card. Built per RECIPIENT: two sides of a shared ticket do
    not necessarily read the same language, and an instruction in the wrong one
    is answered in the wrong one.

    Args:
        ticket: The stopped ticket.
        language: The recipient's language.

    Returns:
        The absolute chat URL carrying the instruction.
    """
    from urllib.parse import quote

    sentence = WorkboardMessages.finish_in_chat(ticket.title, str(ticket.id), language)
    return f"{settings.frontend_url.rstrip('/')}/dashboard/chat?intent={quote(sentence)}"


def excerpt_of(comment: str | None) -> str:
    """The beginning of what LIA wrote, short enough for a push notification.

    Args:
        comment: The comment body, or None when the run left none.

    Returns:
        A bounded, single-line excerpt; empty when there is nothing to quote.
    """
    if not comment:
        return ""
    flat = " ".join(comment.split())
    if len(flat) <= WORKBOARD_NOTIFICATION_EXCERPT_MAX_CHARS:
        return flat
    return flat[: WORKBOARD_NOTIFICATION_EXCERPT_MAX_CHARS - 1].rstrip() + "…"


def notification_body(
    event: WorkboardEvent,
    ticket: WorkboardTicket,
    *,
    language: str,
    comment: str | None = None,
    intent_url: str = "",
    ticket_url: str = "",
    reader_id: UUID | None = None,
) -> str:
    """The sentence one recipient reads.

    Args:
        event: What happened.
        ticket: The ticket it happened to.
        language: The recipient's language — two sides of a shared ticket do
            not necessarily read the same one.
        comment: What was written on the ticket, when the event quotes it:
            LIA's answer, or a person's comment.
        intent_url: The chat deep link that finishes a stopped run.
        ticket_url: Where the ticket lives — the link a confirmation is
            answered through.
        reader_id: Who reads it. Named, the title of a ticket they did not
            write is quoted literally; a person's comment always is.

    Returns:
        The localized body.
    """
    handed_to_them_all = (
        event is WorkboardEvent.ASSIGNED and ticket.assignee_kind == AssigneeKind.ADMIN.value
    )
    title, excerpt = ticket.title, excerpt_of(comment)
    if reader_id is not None and reader_id != ticket.owner_user_id:
        title = markdown_literal(title)
    if event is WorkboardEvent.COMMENTED:
        # Cut first, quoted after: a cut never lands inside a reference.
        excerpt = markdown_literal(excerpt)
    return ProactiveMessages.workboard_body(
        _HANDED_TO_THE_ADMINISTRATION if handed_to_them_all else event.value,
        title,
        language,
        excerpt=excerpt,
        intent_url=intent_url,
        ticket_url=ticket_url,
    )


def told_as_an_administrator(ticket: WorkboardTicket, reader_id: UUID) -> bool:
    """Whether an account is told of a ticket by its ROLE, not because it is theirs.

    The administration holds the ticket and somebody else wrote it. An
    administrator who filed one themselves reads their own ticket.

    Args:
        ticket: The ticket.
        reader_id: The account told.

    Returns:
        True when the words are another account's, shown to an administrator.
    """
    return ticket.assignee_kind == AssigneeKind.ADMIN.value and reader_id != ticket.owner_user_id


@lru_cache(maxsize=1)
def _notice_lines() -> dict[str, str]:
    """What a model reads of such a notice, read once from the store."""
    return dict(parse_prompt_sections(read_prompt_file("workboard_notice_lines"), 2))


def _administration_marks(event: WorkboardEvent, ticket: WorkboardTicket) -> dict[str, Any]:
    """The two marks of a notice told to an administrator about another's ticket.

    Args:
        event: What happened.
        ticket: The ticket, held by the administration.

    Returns:
        The declaration the archive and the readers of a conversation read, and
        what a model reads of the message: the fact, never the words.
    """
    lines = _notice_lines()
    view = lines["notice"].format(
        happened=lines[event.value], ticket_id=ticket.id, lane=ticket.feedback_lane
    )
    return {
        FIELD_ADMINISTRATION_NOTICE: True,
        MODEL_VIEW_KEY: {"version": MODEL_VIEW_VERSION, "content": view},
    }


def notification_metadata(
    event: WorkboardEvent,
    ticket: WorkboardTicket,
    *,
    board_url: str,
    ticket_url: str,
    intent_url: str = "",
    reader_id: UUID | None = None,
) -> dict[str, Any]:
    """What the frontend draws the action row from, and what the reader's model is told.

    ``type`` is added by the dispatcher (``proactive_workboard``), which is why
    it is absent here: two places writing it is one place too many.

    Args:
        event: What happened — the frontend switches its actions on it.
        ticket: The ticket it happened to.
        board_url: Where the board lives.
        ticket_url: Where this ticket lives.
        intent_url: Present on ``waiting`` only; an empty string elsewhere is
            omitted rather than sent empty.
        reader_id: Who is told. Named, an administrator told of another account's
            ticket gets a notice of the administration
            (:func:`told_as_an_administrator`).

    Returns:
        The bounded metadata payload.
    """
    payload: dict[str, Any] = {
        "event": event.value,
        "ticket_id": str(ticket.id),
        "ticket_title": ticket.title,
        "board_url": board_url,
        "ticket_url": ticket_url,
    }
    if intent_url:
        payload["intent"] = intent_url
    if reader_id is not None and told_as_an_administrator(ticket, reader_id):
        payload |= _administration_marks(event, ticket)
    return payload
