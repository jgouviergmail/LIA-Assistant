"""The seven gestures of a resident (spec 2026-12-22, « Gestures »).

A gesture is one thing the holder of a lived-in account does: say something to LIA, answer
the card that waits in a discussion, read a discussion, keep its notebook, rest. They are
handed to the holder's loop through the port as plain data (a name, its written
description, the shape of its arguments, a coroutine): the resident's domain knows nothing
of the framework that offers them to a model.

Each answers a bounded text, written from ``resident_result_lines.txt``, that names facts
the code established — what ran, what did not, and why; none promises more than it did.
What a turn may be is the DOOR's decision (a card that waits is answered first, a
discussion reset since is refused, a busy account runs nothing): a gesture says the door's
reading, and refuses by itself only what it knows alone (no words, too many of them, an
answer the card does not list).

One gesture runs at a time: a reply may carry several calls, started together, and the
account does one thing at a time. Once the resident rests, every later gesture answers
that the session is over and does nothing; a rest itself is never refused, so a session
that asks for one always ends on it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final, assert_never
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as SchemaError

from src.core.config import settings
from src.core.constants import (
    CHAT_MESSAGE_MAX_LENGTH,
    ENTITY_RESOLUTION_MAX_CANDIDATES_CAP,
    HITL_EDIT_INSTRUCTIONS_MAX_CHARS,
    RESIDENT_REST_LINE_MAX_CHARS,
)
from src.core.exceptions import BaseAPIException, CacheError
from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.resident.charter import GESTURES, gesture_descriptions, result_line, set_in
from src.domains.resident.notebook import Notebook, NoteOutcome
from src.domains.resident.rest import held_rest
from src.domains.resident.vocabulary import NoteCode
from src.domains.resident.wake_packet import Discussion, WakeFacts, own_discussions
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.message_view import written_stamp
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_resident import resident_gestures_total
from src.infrastructure.resident.assistant_gateway import (
    CARD_ACTION_REFUSED_CODE,
    CardAction,
    CardAnswer,
    DiscussionReading,
    DiscussionRef,
    Gesture,
    ResidentTurn,
    TurnOutcome,
    TurnReading,
    WaitingCard,
    get_resident_gateway,
)

logger = get_logger(__name__)

_MAIN: Final = "main"
#: What `say` takes for a discussion to open: `new: <title>`.
_NEW: Final = "new:"
#: The code of a title the catalogue cannot keep, said before the catalogue is asked.
_INVALID_TITLE: Final = "invalid_title"
_UNKNOWN: Final = "unknown"
#: How much of a name the resident typed is said back to it.
_ECHO_MAX_CHARS: Final = 100

#: The line each outcome of the notebook is told with: complete over ``NoteCode``.
NOTE_LINES: Final[Mapping[NoteCode, str]] = {
    NoteCode.KEPT: "note_kept",
    NoteCode.REWRITTEN: "note_rewritten",
    NoteCode.DROPPED: "note_dropped",
    NoteCode.OVER_LIMIT: "note_over_limit",
    NoteCode.NO_SUCH_NOTE: "note_no_such",
    NoteCode.EMPTY: "note_empty",
    NoteCode.UNAVAILABLE: "note_unavailable",
}


@dataclass(slots=True)
class SessionCounters:
    """What a session did, counted as it does it: facts of the administrator's journal.

    Attributes:
        steps: Replies its model was asked for: the unit of the session's bound,
            counted by the session itself.
        turns: Turns of LIA's it started — a generation ran, whatever became of it.
        cards: Cards it answered — the answer's turn ran.
    """

    steps: int = 0
    turns: int = 0
    cards: int = 0


@dataclass(frozen=True, slots=True)
class RestRequest:
    """The rest a resident asked for, as the session will write it.

    Attributes:
        asked_seconds: What it asked for.
        seconds: What the bounds hold it to.
        line: The sentence it left itself for its next wake, or None when it left none.
    """

    asked_seconds: int
    seconds: int
    line: str | None


@dataclass(slots=True)
class SessionContext:
    """One session, as its gestures read and write it.

    Attributes:
        user_id: The lived-in account.
        session_id: The session: stamped on every row a turn of it writes.
        zone: The account's display zone, in which a message is dated.
        main_id: The account's main discussion; None while it has none.
        annexes: Its other discussions, each with the generation that was read.
        counters: What the session did so far.
        rest: The rest it asked for, once it has: the session is then over.
    """

    user_id: UUID
    session_id: UUID
    zone: ZoneInfo
    main_id: UUID | None
    annexes: dict[UUID, int]
    counters: SessionCounters = field(default_factory=SessionCounters)
    rest: RestRequest | None = None

    @classmethod
    def at_wake(cls, user_id: UUID, session_id: UUID, facts: WakeFacts) -> SessionContext:
        """The session a wake starts, with the discussions its packet listed.

        Args:
            user_id: The lived-in account.
            session_id: The session's id.
            facts: What the wake packet read.

        Returns:
            The session's context.
        """
        main_id, annexes = _split(facts.discussions)
        return cls(
            user_id=user_id,
            session_id=session_id,
            zone=facts.zone,
            main_id=main_id,
            annexes=annexes,
        )


def _split(discussions: Iterable[Discussion]) -> tuple[UUID | None, dict[UUID, int]]:
    """The main discussion's id, and every other one with its generation."""
    main_id: UUID | None = None
    annexes: dict[UUID, int] = {}
    for one in discussions:
        if one.main:
            main_id = one.conversation_id
        else:
            annexes[one.conversation_id] = one.revision
    return main_id, annexes


class _Arguments(BaseModel):
    """The shape of a gesture's arguments: nothing undeclared is taken."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class SayArguments(_Arguments):
    """What `say` takes."""

    text: str = Field(description="What you say to LIA.")
    discussion: str = Field(
        default=_MAIN,
        description="`main`, the id of a discussion listed at your wake, or `new: <title>`.",
    )


class AnswerCardArguments(_Arguments):
    """What `answer_card` takes."""

    action: CardAction = Field(description="Your answer to the card.")
    discussion: str = Field(
        default=_MAIN, description="Where the card waits: `main`, or a discussion's id."
    )
    instructions: str | None = Field(
        default=None, description="With `edit`: how the draft must change."
    )
    option: int | None = Field(
        default=None, description="With `select`: the number of the item chosen, counted from 1."
    )


class ReadDiscussionArguments(_Arguments):
    """What `read_discussion` takes."""

    last: int = Field(description="How many messages to read, counted from the end.")
    discussion: str = Field(default=_MAIN, description="`main`, or a discussion's id.")


class WriteNoteArguments(_Arguments):
    """What `write_note` takes."""

    text: str = Field(description="The note's words.")


class RewriteNoteArguments(_Arguments):
    """What `rewrite_note` takes."""

    number: int = Field(description="Which note, counted from 1.")
    text: str = Field(description="Its new words.")


class DropNoteArguments(_Arguments):
    """What `drop_note` takes."""

    number: int = Field(description="Which note, counted from 1.")


class RestArguments(_Arguments):
    """What `rest` takes."""

    seconds: int = Field(description="In how many seconds you want to wake.")
    line: str = Field(default="", description="One sentence you will read first at that wake.")


@dataclass(frozen=True, slots=True)
class _Place:
    """A discussion a gesture named: how lines say it, and how the door is told it."""

    name: str
    ref: DiscussionRef | None


@dataclass(frozen=True, slots=True)
class _Told:
    """What a gesture answers.

    Attributes:
        line: The key of the line that says what came of it: what the gesture is counted
            under (``resident_gestures_total``).
        text: The whole answer, as the resident reads it.
    """

    line: str
    text: str


def _line(key: str, **values: object) -> _Told:
    """An answer of one line (see :func:`charter.result_line`)."""
    return _Told(key, result_line(key, **values))


class _Hands:
    """The gestures of one session, bound to its context."""

    def __init__(self, session: SessionContext) -> None:
        self._session = session
        self._one_at_a_time = asyncio.Lock()

    def gestures(self) -> tuple[Gesture[Any], ...]:
        """The seven gestures, in the order the charter names them."""
        described = gesture_descriptions()
        acts: dict[str, tuple[type[BaseModel], Callable[[Any], Awaitable[_Told]]]] = {
            "say": (SayArguments, self._say),
            "answer_card": (AnswerCardArguments, self._answer_card),
            "read_discussion": (ReadDiscussionArguments, self._read_discussion),
            "write_note": (WriteNoteArguments, self._write_note),
            "rewrite_note": (RewriteNoteArguments, self._rewrite_note),
            "drop_note": (DropNoteArguments, self._drop_note),
            "rest": (RestArguments, self._rest),
        }
        return tuple(
            Gesture(
                name=name,
                description=described[name],
                arguments=acts[name][0],
                run=self._guarded(name, acts[name][1]),
            )
            for name in GESTURES
        )

    def _guarded(
        self, name: str, act: Callable[[Any], Awaitable[_Told]]
    ) -> Callable[[Any], Awaitable[str]]:
        """A gesture as its loop calls it: one at a time, never after a rest, always answered."""

        async def run(given: Any) -> str:
            async with self._one_at_a_time:
                told = await self._made(name, act, given)
            resident_gestures_total.labels(gesture=name, outcome=told.line).inc()
            return _bounded(told.text)

        return run

    async def _made(self, name: str, act: Callable[[Any], Awaitable[_Told]], given: Any) -> _Told:
        """Make one gesture, unless the session is over; a defect of it is an answer too."""
        if self._session.rest is not None:
            return _line("resting")
        try:
            return await act(given)
        except Exception as broken:  # noqa: BLE001 — a gesture always answers its loop
            logger.exception(
                "resident_gesture_broke",
                gesture=name,
                user_id=str(self._session.user_id),
                error_type=type(broken).__name__,
            )
            return _line("gesture_failed", code=type(broken).__name__)

    # --- where --------------------------------------------------------------------

    async def _read_discussions(self) -> None:
        """Read the account's discussions again: one opened, reset or removed since."""
        async with get_db_context() as db:
            found = await own_discussions(db, self._session.user_id)
        self._session.main_id, self._session.annexes = _split(found)

    async def _place(self, named: str) -> _Place | None:
        """The discussion a gesture names.

        Args:
            named: `main`, or the id of one of the account's discussions.

        Returns:
            The place, or None when it is none of the account's.
        """
        name = named.strip()
        if not name or name.lower() == _MAIN:
            return _Place(_MAIN, None)
        try:
            identity = UUID(name)
        except ValueError:
            return None
        if identity == self._session.main_id:
            return _Place(_MAIN, None)
        if identity not in self._session.annexes:
            await self._read_discussions()
        revision = self._session.annexes.get(identity)
        return (
            None if revision is None else _Place(str(identity), DiscussionRef(identity, revision))
        )

    async def _open(self, title: str) -> _Place | _Told:
        """Open a discussion of the account's.

        Args:
            title: Its title; empty leaves it to the first message written there.

        Returns:
            The place, or the line saying why none was opened.
        """
        try:
            request = ConversationCreateRequest(request_id=uuid4(), title=title or None)
        except SchemaError:
            return _line("discussion_not_opened", code=_INVALID_TITLE)
        try:
            async with get_db_context() as db:
                created = await ConversationCatalogueService(db).create_secondary(
                    self._session.user_id, request
                )
        except BaseAPIException as refused:
            return _line("discussion_not_opened", code=type(refused).__name__)
        identity, revision = created.conversation.id, created.conversation.revision
        self._session.annexes[identity] = revision
        return _Place(str(identity), DiscussionRef(identity, revision))

    # --- a turn -------------------------------------------------------------------

    async def _speak(self, place: _Place, words: str, answer: CardAnswer | None) -> TurnReading:
        """Run one turn through the door, once, and count what ran."""
        session = self._session
        reading = await get_resident_gateway().speak(
            ResidentTurn(session.user_id, session.session_id, place.ref, words, answer)
        )
        if reading.ran:
            session.counters.turns += 1
            if answer is not None:
                session.counters.cards += 1
        return reading

    async def _told(self, reading: TurnReading, place: _Place, *, answering: bool) -> _Told:
        """What became of a turn, as the resident reads it.

        Args:
            reading: The door's reading.
            place: Where the turn was asked.
            answering: Whether the turn answered a card (it then knows what waits there).

        Returns:
            The lines of the result.
        """
        match reading.outcome:
            case TurnOutcome.ANSWERED:
                return _answered(reading.text)
            case TurnOutcome.ASKED:
                return _asked(reading, place)
            case TurnOutcome.QUESTION_WAITS:
                return _waits(reading.card, place, answering=answering)
            case TurnOutcome.BUSY:
                return _line("busy")
            case TurnOutcome.STALE:
                return _line("stale", discussion=place.name)
            case TurnOutcome.CHANGED:
                await self._read_discussions()
                return _line("changed", discussion=place.name)
            case TurnOutcome.FAILED:
                return _failed(reading)
            case _:
                assert_never(reading.outcome)

    async def _say(self, given: SayArguments) -> _Told:
        words = given.text.strip()
        if not words:
            return _line("no_words")
        if len(words) > CHAT_MESSAGE_MAX_LENGTH:
            return _line("too_long", limit=CHAT_MESSAGE_MAX_LENGTH, size=len(words))
        named = given.discussion.strip()
        if not named.lower().startswith(_NEW):
            place = await self._place(named)
            if place is None:
                return _line("no_such_discussion", discussion=_echo(named))
            return await self._told(await self._speak(place, words, None), place, answering=False)
        opened = await self._open(named[len(_NEW) :].strip())
        if isinstance(opened, _Told):
            return opened
        told = await self._told(await self._speak(opened, words, None), opened, answering=False)
        where = result_line("discussion_opened", discussion=opened.name)
        return _Told(told.line, f"{where}\n{told.text}")

    async def _answer_card(self, given: AnswerCardArguments) -> _Told:
        place = await self._place(given.discussion)
        if place is None:
            return _line("no_such_discussion", discussion=_echo(given.discussion.strip()))
        instructions = (given.instructions or "").strip()
        refused = _answer_refused(given, instructions)
        if refused is not None:
            return refused
        try:
            cards = await get_resident_gateway().waiting(self._session.user_id)
        except CacheError:
            return _line("waiting_unread")
        card = await self._card_in(place, cards)
        if card is None:
            return _line("no_card_waits", discussion=place.name)
        if card.in_words:
            return _waits(card, place, answering=True)
        if given.action not in card.answers:
            return _line("card_not_listed", answers=_answers(card))
        answer = CardAnswer(
            card.question_id,
            given.action,
            instructions=instructions if given.action is CardAction.EDIT else None,
            option=given.option if given.action is CardAction.SELECT else None,
        )
        reading = await self._speak(place, _words(answer), answer)
        return await self._told(reading, place, answering=True)

    async def _card_in(self, place: _Place, cards: tuple[WaitingCard, ...]) -> WaitingCard | None:
        """The card that waits in a place, among those that wait for the account."""
        identity = place.ref.conversation_id if place.ref is not None else self._session.main_id
        if identity is None and cards:
            # The main discussion did not exist at the wake: it may now.
            await self._read_discussions()
            identity = self._session.main_id
        return next((card for card in cards if card.conversation_id == identity), None)

    async def _read_discussion(self, given: ReadDiscussionArguments) -> _Told:
        place = await self._place(given.discussion)
        if place is None:
            return _line("no_such_discussion", discussion=_echo(given.discussion.strip()))
        reading = await get_resident_gateway().read(self._session.user_id, place.ref, given.last)
        if reading is None:
            await self._read_discussions()
            return _line("changed", discussion=place.name)
        if not reading.shown:
            return _line("discussion_empty", discussion=place.name)
        return _discussion(place.name, reading, self._session.zone)

    # --- the notebook -------------------------------------------------------------

    async def _write_note(self, given: WriteNoteArguments) -> _Told:
        async with get_db_context() as db:
            outcome = await Notebook(db, self._session.user_id).write(given.text)
        return _note_told(outcome, outcome.count)

    async def _rewrite_note(self, given: RewriteNoteArguments) -> _Told:
        async with get_db_context() as db:
            outcome = await Notebook(db, self._session.user_id).rewrite(given.number, given.text)
        return _note_told(outcome, given.number)

    async def _drop_note(self, given: DropNoteArguments) -> _Told:
        async with get_db_context() as db:
            outcome = await Notebook(db, self._session.user_id).drop(given.number)
        return _note_told(outcome, given.number)

    # --- the rest -----------------------------------------------------------------

    async def _rest(self, given: RestArguments) -> _Told:
        line = given.line.strip()
        limit = RESIDENT_REST_LINE_MAX_CHARS
        seconds = held_rest(
            given.seconds,
            0,
            minimum=settings.resident_min_rest_seconds,
            maximum=settings.resident_max_rest_seconds,
        )
        self._session.rest = RestRequest(
            asked_seconds=given.seconds, seconds=seconds, line=line[:limit] or None
        )
        told = (
            _line("rest_recorded", seconds=seconds)
            if seconds == given.seconds
            else _line("rest_held", asked=given.seconds, seconds=seconds)
        )
        if len(line) <= limit:
            return told
        cut = result_line("rest_line_cut", size=len(line), limit=limit)
        return _Told(told.line, f"{told.text}\n{cut}")


def build_gestures(session: SessionContext) -> tuple[Gesture[Any], ...]:
    """The gestures of one session.

    Args:
        session: The session they read and write.

    Returns:
        The seven gestures, in the order the charter names them.
    """
    return _Hands(session).gestures()


def _bounded(told: str) -> str:
    """A result held to the bound of what is handed to the resident, the cut stated."""
    limit = settings.resident_result_max_chars
    if len(told) <= limit:
        return told
    return f"{told[:limit]}\n{result_line('cut', more=len(told) - limit)}"


def _echo(named: str) -> str:
    """What the resident typed for a discussion, said back within a bound."""
    return named[:_ECHO_MAX_CHARS]


def _answers(card: WaitingCard) -> str:
    """The answers a card takes, as a line lists them."""
    return ", ".join(answer.value for answer in card.answers)


def _answered(text: str) -> _Told:
    words = text.strip()
    return _line("answered", answer=set_in(words)) if words else _line("answered_nothing")


def _asked(reading: TurnReading, place: _Place) -> _Told:
    """A turn that stopped on a question: how to answer it first, then what was read."""
    card = reading.card
    if card is None:
        return _answered(reading.text)
    how = _how_to_answer(card, place, in_words="asked_in_words", as_card="asked_card")
    told = [how.text, _the_question(card)]
    said = reading.text.strip()
    if said:
        told.append(result_line("said_before", answer=set_in(said)))
    return _Told(how.line, "\n".join(told))


def _waits(card: WaitingCard | None, place: _Place, *, answering: bool) -> _Told:
    """Nothing ran because something waits there.

    Args:
        card: What waits, when it could be read.
        place: Where.
        answering: Whether the gesture was answering a card. A question asked in words
            that kept a MESSAGE from running cannot be answered by saying it again: it
            is told as something that waits, to try again once it has gone.

    Returns:
        The lines of the result.
    """
    if card is None or (card.in_words and not answering):
        return _line("question_waits_unread", discussion=place.name)
    how = _how_to_answer(
        card, place, in_words="question_waits_in_words", as_card="question_waits_card"
    )
    return _Told(how.line, f"{how.text}\n{_the_question(card)}")


def _how_to_answer(card: WaitingCard, place: _Place, *, in_words: str, as_card: str) -> _Told:
    """The first line of a result about a waiting question: how it is answered.

    Args:
        card: The question.
        place: Where it waits.
        in_words: The line's key for a question answered by saying something.
        as_card: The line's key for a card answered by `answer_card`.

    Returns:
        The rendered line.
    """
    if card.in_words:
        return _line(in_words, discussion=place.name)
    return _line(
        as_card, discussion=place.name, question_id=card.question_id, answers=_answers(card)
    )


def _the_question(card: WaitingCard) -> str:
    return result_line(
        "the_question" if card.in_words else "the_card", question=set_in(card.question)
    )


def _failed(reading: TurnReading) -> _Told:
    if reading.error_code == CARD_ACTION_REFUSED_CODE and reading.card is not None:
        return _line("card_action_refused", answers=_answers(reading.card))
    code = reading.error_code or _UNKNOWN
    return _line("failed" if reading.ran else "not_started", code=code)


def _answer_refused(given: AnswerCardArguments, instructions: str) -> _Told | None:
    """What an answer lacks by itself, before anything is read; None when it lacks nothing."""
    if given.action is CardAction.EDIT:
        if not instructions:
            return _line("edit_needs_instructions")
        if len(instructions) > HITL_EDIT_INSTRUCTIONS_MAX_CHARS:
            return _line(
                "instructions_too_long",
                limit=HITL_EDIT_INSTRUCTIONS_MAX_CHARS,
                size=len(instructions),
            )
    if given.action is CardAction.SELECT and (
        given.option is None or not 1 <= given.option <= ENTITY_RESOLUTION_MAX_CANDIDATES_CAP
    ):
        return _line("select_needs_option", max=ENTITY_RESOLUTION_MAX_CANDIDATES_CAP)
    return None


def _words(answer: CardAnswer) -> str:
    """The holder's words beside its answer: archived as its message, as a card's label is."""
    if answer.action is CardAction.EDIT and answer.instructions:
        return answer.instructions
    if answer.action is CardAction.SELECT and answer.option is not None:
        return f"{answer.action.value} {answer.option}"
    return answer.action.value


def _discussion(name: str, reading: DiscussionReading, zone: ZoneInfo) -> _Told:
    """The end of a discussion: as many of its last messages as the bound holds, whole.

    The newest are kept: a message is left out whole, from the oldest, and the first line
    says how many are shown of how many the discussion holds.
    """
    written = [
        result_line(
            "message_line",
            stamp=written_stamp(one.written_at, zone),
            author=result_line("author_you" if one.mine else "author_lia"),
            text=set_in(one.text),
        )
        for one in reading.shown
    ]
    head = result_line("discussion_read", discussion=name, shown=len(written), total=reading.total)
    room = settings.resident_result_max_chars - len(head)
    kept: list[str] = []
    for line in reversed(written):
        room -= len(line) + 1
        if kept and room < 0:
            break
        kept.append(line)
    kept.reverse()
    told = _line("discussion_read", discussion=name, shown=len(kept), total=reading.total)
    return _Told(told.line, "\n".join([told.text, *kept]))


def _note_told(outcome: NoteOutcome, number: int) -> _Told:
    """What became of a gesture on the notebook."""
    return _line(
        NOTE_LINES[outcome.code],
        number=number,
        size=outcome.size,
        limit=outcome.limit,
        count=outcome.count,
    )
