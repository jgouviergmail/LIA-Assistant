"""Injected boundary between the resident's domain and the assistant (spec 2026-12-22).

The resident's domain owns no agent dependency and the agents know nothing of it: they meet
here, as the channels do (``infrastructure/channels/assistant_gateway.py``). The agents
install their implementation at boot (``domains/agents/api/resident_gateway.py``); a session
of the resident reaches a turn through it and through nothing else.

Everything that crosses is plain data. What the holder of a lived-in account may answer a
waiting card with is a CLOSED vocabulary (:class:`CardAction`): the wire knows more — a
confirmation that also grants its act for good, a confirmation that narrows a run — and none
of it leaves this door.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Final
from uuid import UUID

from pydantic import BaseModel

from src.core.hitl_question import AskedDraft

#: The account is unknown or may no longer run (deactivated, deleted): nothing ran.
ACCOUNT_UNAVAILABLE_CODE: Final = "account_unavailable"
#: The card that waits does not take the answer given (an edit with no instructions, an
#: option on a card that offers none…): nothing ran, and the card still waits.
CARD_ACTION_REFUSED_CODE: Final = "card_action_refused"


class TurnOutcome(StrEnum):
    """How a turn the holder asked for ended.

    Every member is produced by the door and read by the resident's gestures. ``ran`` on
    the reading says beside it whether anything was started.
    """

    ANSWERED = "answered"  # The turn ran to its end: the text is LIA's answer.
    ASKED = "asked"  # The turn ran and stopped on a question: the card is it.
    FAILED = "failed"  # The turn did not complete: the error code says why.
    BUSY = "busy"  # Nothing ran: the account is running something else.
    STALE = "stale"  # Nothing ran: what the turn answered is no longer what waits.
    CHANGED = "changed"  # Nothing ran: the discussion was reset or removed since it was read.
    QUESTION_WAITS = "question_waits"  # Nothing ran: what waits there is answered first.


class CardAction(StrEnum):
    """What the holder may answer a waiting card with."""

    CONFIRM = "confirm"
    CANCEL = "cancel"
    EDIT = "edit"
    SELECT = "select"


@dataclass(frozen=True, slots=True)
class CardAnswer:
    """The holder's answer to the card that waits in a discussion.

    Attributes:
        question_id: The id of the card answered: it must still be the one waiting.
        action: What is answered.
        instructions: How the draft must change — with ``EDIT``, required.
        option: Which option, counted from 1 — with ``SELECT``, required.
    """

    question_id: str
    action: CardAction
    instructions: str | None = None
    option: int | None = None


@dataclass(frozen=True, slots=True)
class DiscussionRef:
    """A discussion as its reader saw it: its id, and the generation that was read."""

    conversation_id: UUID
    revision: int


@dataclass(frozen=True, slots=True)
class WaitingCard:
    """A question that waits for the account's holder, in plain text.

    Attributes:
        conversation_id: The discussion it waits in.
        question_id: What an answer must name.
        kind: The question's kind — a bounded word (``draft_critique``, ``clarification``…).
        question: The question, with the facts of its card, as plain text.
        drafts: Every draft it asks to confirm now, in order.
        answers: The answers this card takes; the others are refused before any turn.
        in_words: True when saying something in the discussion answers it (a
            clarification, a choice among shown items); False when only a card answer does.
    """

    conversation_id: UUID
    question_id: str
    kind: str
    question: str
    drafts: tuple[AskedDraft, ...]
    answers: tuple[CardAction, ...]
    in_words: bool


@dataclass(frozen=True, slots=True)
class TurnReading:
    """What a turn handed back.

    Attributes:
        outcome: How it ended.
        text: LIA's words, as plain text; empty when none were said.
        card: The question the turn stopped on, or the one that kept it from running.
        run_id: The run the turn was filed under, when it ran.
        error_code: A bounded code on failure: one of this module's, or the turn's own.
        ran: Whether a generation was started. False means nothing was said to LIA and
            nothing was done; True on a failure means the turn may have acted.
    """

    outcome: TurnOutcome
    text: str = ""
    card: WaitingCard | None = None
    run_id: str | None = None
    error_code: str | None = None
    ran: bool = False


@dataclass(frozen=True, slots=True)
class ResidentTurn:
    """One thing the holder says to LIA, or answers a card with.

    Attributes:
        user_id: The lived-in account.
        session_id: The resident's session that asks: stamped on every row the turn writes.
        discussion: Where — None names the account's main discussion.
        text: The holder's words, archived as its message; never empty.
        answer: The answer to the card waiting there, when the turn is one.
    """

    user_id: UUID
    session_id: UUID
    discussion: DiscussionRef | None
    text: str
    answer: CardAnswer | None = None


@dataclass(frozen=True, slots=True)
class Arrival:
    """Something LIA wrote to the account that no turn of its holder asked for.

    Attributes:
        conversation_id: The discussion it was written in.
        written_at: When.
        text: Its words, as plain text.
    """

    conversation_id: UUID
    written_at: datetime
    text: str


@dataclass(frozen=True, slots=True)
class Arrivals:
    """What arrived since an instant: the exact count, and the first ones.

    Attributes:
        total: How many arrived, whatever is shown.
        shown: The oldest of them, in the order they were written.
        newest: When the newest of ALL of them was written, shown or not; None when
            nothing arrived. A reading settles on it before it leaves a mark.
    """

    total: int
    shown: tuple[Arrival, ...]
    newest: datetime | None


@dataclass(frozen=True, slots=True)
class DiscussionMessage:
    """One message of a discussion, as the chat shows it.

    Attributes:
        written_at: When.
        mine: True for the holder's own words, False for LIA's.
        text: Its words, as plain text.
    """

    written_at: datetime
    mine: bool
    text: str


@dataclass(frozen=True, slots=True)
class DiscussionReading:
    """The end of a discussion: its exact size, and its last messages.

    Attributes:
        total: How many messages the chat shows there.
        shown: The last of them, oldest first.
    """

    total: int
    shown: tuple[DiscussionMessage, ...]


@dataclass(frozen=True, slots=True)
class Gesture[A: BaseModel]:
    """One thing the holder's loop may do, as it is offered to a model.

    Plain data: whoever runs the loop wraps it in its own framework's tool.

    Attributes:
        name: What the model calls it.
        description: What it does, as the model reads it.
        arguments: The shape of what it takes; a call that does not fit it runs nothing.
        run: Does it with arguments of that shape, and answers a bounded text. It
            answers every failure of its own; only a cancellation raises.
    """

    name: str
    description: str
    arguments: type[A]
    run: Callable[[A], Awaitable[str]]


class MindOutcome(StrEnum):
    """How the holder's loop ended, as the loop saw it; the session says what it means."""

    STOPPED = "stopped"  # It was refused another call: the session was over.
    BOUND = "bound"  # It reached its bound of steps, or what its model can hold.
    NO_GESTURE = "no_gesture"  # Its model answered without making any gesture.
    REFUSED = "refused"  # The provider declined a reply: none of its gestures ran.
    TRUNCATED = "truncated"  # The provider cut a reply: none of its gestures ran.
    FAILED = "failed"  # A call failed, or the loop outlasted every step at its bound.


@dataclass(frozen=True, slots=True)
class MindRun:
    """One session of the holder's own loop: a model, its gestures, and nothing else.

    Attributes:
        user_id: The lived-in account: its calls are accounted to it.
        session_id: The session.
        run_id: The run its calls are filed under.
        charter_values: What the charter's placeholders hold now.
        opening: What it reads first: the wake packet.
        gestures: What it may do. Those of one reply are made one after the other, in
            the order the reply made them.
        max_steps: The most replies it may be asked for; one reply is one step, whatever
            the gestures it makes.
        may_go_on: Asked before every model call, once what the previous one cost is the
            account's. False ends the loop there, at no cost.
    """

    user_id: UUID
    session_id: UUID
    run_id: str
    charter_values: Mapping[str, str]
    opening: str
    gestures: tuple[Gesture[Any], ...]
    max_steps: int
    may_go_on: Callable[[], Awaitable[bool]]


@dataclass(frozen=True, slots=True)
class MindReading:
    """How a loop ended.

    Attributes:
        outcome: How.
        replies: How many replies came back, a declined or a cut one included: past the
            first, the model has read its opening.
        error_code: A bounded word on a failure or a refusal: its kind, never its text.
    """

    outcome: MindOutcome
    replies: int
    error_code: str | None = None


@dataclass(frozen=True)
class ResidentAssistantGateway:
    """What the assistant offers a lived-in account's holder."""

    #: Run one turn, once, and hand back what it produced. A refusal and a failure are
    #: readings; a cancellation raises, and so does a turn handed with no words.
    speak: Callable[[ResidentTurn], Awaitable[TurnReading]]
    #: The question waiting in each of the account's discussions. A question store that
    #: cannot be read raises ``CacheError`` (``core/exceptions``): never « nothing waits ».
    waiting: Callable[[UUID], Awaitable[tuple[WaitingCard, ...]]]
    #: What LIA wrote to the account after an instant, its holder's own turns left out:
    #: (account, since, how many to show).
    arrivals: Callable[[UUID, datetime, int], Awaitable[Arrivals]]
    #: The last messages of one discussion: (account, discussion, how many). None when
    #: the discussion is no longer what its reference names.
    read: Callable[[UUID, DiscussionRef | None, int], Awaitable[DiscussionReading | None]]
    #: Run the holder's own loop once, on its slot and under its own accounting, and say
    #: how it ended. Every failure is a reading; only a cancellation raises.
    think: Callable[[MindRun], Awaitable[MindReading]]


_gateway: ResidentAssistantGateway | None = None


def configure_resident_gateway(
    gateway: ResidentAssistantGateway | None,
) -> ResidentAssistantGateway | None:
    """Install the assistant's implementation, or withdraw it.

    Args:
        gateway: The implementation, or None at shutdown.

    Returns:
        What was installed before.
    """
    global _gateway
    previous, _gateway = _gateway, gateway
    return previous


def get_resident_gateway() -> ResidentAssistantGateway:
    """The installed door.

    Returns:
        The assistant's implementation.

    Raises:
        RuntimeError: None is installed (the capability is off, or the boot has not
            reached it): a session never falls back to another way into a turn.
    """
    if _gateway is None:
        raise RuntimeError("Resident assistant gateway is not initialized")
    return _gateway
