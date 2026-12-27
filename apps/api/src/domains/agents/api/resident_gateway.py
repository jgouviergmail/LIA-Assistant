"""Assistant-owned implementation of the resident's door, injected at startup (spec 2026-12-22).

What the holder of a lived-in account says is the account's own turn: the chat's admission,
its stream and its structured decision, through the one engine that runs a turn away from a
browser (``infrastructure/scheduler/out_of_turn_run.stream_instruction``) — a spoken turn
(the account's own mode, its memory, journal and psyche switches, its extractions), run ONCE
(a turn whose outcome is unknown is never run again, ADR-221), in the discussion it names.

Three things are the door's own:

- **The turn runs in a task of its own, in a fresh context.** The session that asks is a
  model's loop with its own accounting and callbacks, and nothing of it may reach the turn
  (its spend, its run authority, its graph's configuration). The task is joined before the
  door answers, on a cancellation too.
- **What waits decides what may be said.** A confirmation waiting in the discussion is
  answered first, by a structured decision that names it and whose action is one of four
  (``CardAction``: never a grant, never a wire alias); a clarification or a choice is
  answered in words, as in the chat (``hitl/question_kinds``). The question is read before
  the turn and held at admission: one that changed in between runs nothing.
- **The holder reads plain text.** The answer, the question and the facts of its card go
  through the one plain-text door (``display/plain_text.markdown_to_plain_text``).
"""

from __future__ import annotations

import asyncio
import contextvars
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, assert_never
from uuid import UUID

from src.core.config import settings
from src.core.constants import (
    CONVERSATION_LIST_DEFAULT_LIMIT,
    RESIDENT_SESSION_PREFIX,
    RESPONSE_DISPLAY_MODE_MARKDOWN,
)
from src.core.conversation_execution import ExecutionRevoked
from src.core.conversation_selection import ConversationSelection
from src.core.conversation_target import ConversationRef
from src.core.exceptions import ResourceConflictError, ResourceNotFoundError
from src.core.field_names import FIELD_ACTION_REQUESTS, FIELD_DRAFT_ID, FIELD_RUN_ID
from src.core.hitl_question import drafts_asked, first_action_request, interaction_type_of
from src.core.stream_codes import HITL_DECISION_STALE_ERROR_CODE
from src.domains.agents.api import hitl_pending
from src.domains.agents.api.resident_mind import think
from src.domains.agents.api.resident_reading import arrivals, read_discussion
from src.domains.agents.api.resident_scope import resident_turn_ctx
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.agents.services.hitl.question_kinds import ANSWERED_BY_NEXT_MESSAGE
from src.domains.agents.services.orchestration.structured_decision import (
    structured_resume_payload,
)
from src.domains.agents.utils.helpers import generate_run_id
from src.domains.conversations.catalogue_repository import ConversationCatalogueRepository
from src.domains.conversations.catalogue_service import (
    ConversationCatalogueService,
    conversation_ref,
)
from src.infrastructure.async_utils import cancel_and_join
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.resident.assistant_gateway import (
    ACCOUNT_UNAVAILABLE_CODE,
    CARD_ACTION_REFUSED_CODE,
    CardAction,
    CardAnswer,
    DiscussionRef,
    ResidentAssistantGateway,
    ResidentTurn,
    TurnOutcome,
    TurnReading,
    WaitingCard,
)
from src.infrastructure.scheduler.out_of_turn_run import (
    RunContext,
    RunOutcome,
    RunResult,
    StreamRequest,
    resolve_run_context,
    stream_instruction,
    unattended_turn_seconds,
)
from src.infrastructure.scheduler.turn_stream_reader import (
    GENERATED_QUESTION_KEY,
    QUESTION_ID_KEY,
    TurnInterrupt,
)

logger = get_logger(__name__)

#: The engine's codes of an admission that found the discussion no longer as it was named.
_DISCUSSION_CHANGED = frozenset({ResourceConflictError.__name__, ResourceNotFoundError.__name__})


@dataclass(frozen=True, slots=True)
class _Situation:
    """What the door read before the turn: where, as whom, and what waits there."""

    target: ConversationRef
    context: RunContext
    pending: Mapping[str, Any] | None


async def _speak(turn: ResidentTurn) -> TurnReading:
    """Run one turn of the holder's, in a task and a context of its own, and join it.

    Args:
        turn: What the holder says or answers.

    Returns:
        What the turn produced. Every refusal and failure is a reading, a defect of the
        door included.

    Raises:
        ValueError: The turn carries no words: a message is never archived empty.
        asyncio.CancelledError: The caller was cancelled; the turn was cancelled and
            joined first, so nothing of it runs beside what follows.
    """
    if not turn.text.strip():
        raise ValueError("A resident's turn carries words")
    task = asyncio.create_task(
        _in_its_own_context(turn),
        name=f"resident_turn_{turn.session_id}",
        context=contextvars.Context(),
    )
    try:
        await asyncio.wait({task})
    except asyncio.CancelledError:
        await cancel_and_join(task)
        raise
    return task.result()


async def _in_its_own_context(turn: ResidentTurn) -> TurnReading:
    """The whole turn, its surface and its session said for its length.

    Args:
        turn: What the holder says or answers.

    Returns:
        What the turn produced.
    """
    surface = answer_surface_ctx.set(AnswerSurface.RESIDENT)
    session = resident_turn_ctx.set(turn.session_id)
    try:
        return await _play(turn)
    except Exception as broken:  # noqa: BLE001 — the door always answers its caller
        # A defect of the door itself. Whether the turn ran is not known any more: it is
        # said to have, since « nothing happened » would be the costlier lie.
        logger.exception(
            "resident_turn_broke", user_id=str(turn.user_id), error_type=type(broken).__name__
        )
        return TurnReading(TurnOutcome.FAILED, error_code=type(broken).__name__, ran=True)
    finally:
        resident_turn_ctx.reset(session)
        answer_surface_ctx.reset(surface)


async def _play(turn: ResidentTurn) -> TurnReading:
    """Read what waits, decide what the turn may be, run it once, read what it said.

    Args:
        turn: What the holder says or answers.

    Returns:
        What the turn produced, or why nothing ran.
    """
    try:
        situation = await _situation(turn)
    except ResourceConflictError, ResourceNotFoundError:
        return TurnReading(TurnOutcome.CHANGED)
    except Exception as unread:  # noqa: BLE001 — said as a failure: nothing ran
        logger.warning(
            "resident_turn_not_started",
            user_id=str(turn.user_id),
            error_type=type(unread).__name__,
        )
        return TurnReading(TurnOutcome.FAILED, error_code=type(unread).__name__)
    if situation is None:
        return TurnReading(TurnOutcome.FAILED, error_code=ACCOUNT_UNAVAILABLE_CODE)

    target, pending = situation.target, situation.pending
    resumed = _run_to_resume(pending)
    if turn.answer is None:
        if pending is not None and (resumed is None or not _in_words(pending)):
            return TurnReading(
                TurnOutcome.QUESTION_WAITS, card=_card_of_pending(target.id, pending)
            )
    elif pending is None or resumed is None or not _names(turn.answer, pending):
        return TurnReading(TurnOutcome.STALE)
    elif not _takes(pending, turn.answer):
        return TurnReading(
            TurnOutcome.FAILED,
            card=_card_of_pending(target.id, pending),
            error_code=CARD_ACTION_REFUSED_CODE,
        )

    result = await stream_instruction(_request(turn, situation.context, target, resumed))
    reading = _reading(result, target)
    if reading.outcome is TurnOutcome.QUESTION_WAITS:
        # A question appeared between the door's read and the admission: say which.
        reading = replace(reading, card=await _card_now_waiting(target))
    return reading


def _names(answer: CardAnswer, pending: Mapping[str, Any]) -> bool:
    """Whether an answer names the very card that waits.

    Stricter than the turn's own check, which lets through a card stored before cards
    had an id: a model's answer is applied to the card it read, or to none.

    Args:
        answer: The holder's answer.
        pending: The waiting question's record.

    Returns:
        True when the record carries an id and the answer names it.
    """
    waiting_id = pending.get(QUESTION_ID_KEY)
    return isinstance(waiting_id, str) and bool(waiting_id) and waiting_id == answer.question_id


async def _card_now_waiting(target: ConversationRef) -> WaitingCard | None:
    """The card to show beside « a question waits », when it can be read.

    Args:
        target: The discussion.

    Returns:
        The card; None when the store cannot be read — the outcome already says that a
        question waits, and the holder reads what waits by its own gesture.
    """
    try:
        return await _waiting_in(target)
    except Exception as unread:  # noqa: BLE001 — the reading stands without its card
        logger.debug("resident_waiting_card_unread", error_type=type(unread).__name__)
        return None


async def _situation(turn: ResidentTurn) -> _Situation | None:
    """Where the turn goes, as whom, and what waits there.

    No session is open while the question store is read.

    Args:
        turn: What the holder says or answers.

    Returns:
        The discussion's frozen target, the account's run context and the question that
        waits there (None when none does); None when the account may not run (unknown,
        deactivated, deleted), and then nothing was created for it.

    Raises:
        ResourceConflictError: The discussion was reset since it was read.
        ResourceNotFoundError: The discussion no longer exists.
        CacheError: The question store cannot be read: unknown is never « none ».
    """
    async with get_db_context() as db:
        context = await resolve_run_context(db, turn.user_id)
        if context is None:
            return None
        target = await ConversationCatalogueService(db).resolve_target(
            turn.user_id, _selection(turn.discussion), create_primary=True
        )
    assert target is not None, "a turn's first use creates the main discussion"
    pending = await hitl_pending.check_pending_hitl_uncached(
        str(target.runtime_id), raise_on_error=True
    )
    return _Situation(target, context, pending or None)


def _selection(discussion: DiscussionRef | None) -> ConversationSelection:
    """The selection a discussion's reference names; none names the main discussion."""
    if discussion is None:
        return ConversationSelection()
    return ConversationSelection(
        conversation_id=discussion.conversation_id, conversation_revision=discussion.revision
    )


def _run_to_resume(pending: Mapping[str, Any] | None) -> str | None:
    """The run a waiting question was asked on, when an answer can resume it."""
    run_id = pending.get(FIELD_RUN_ID) if pending is not None else None
    return run_id if isinstance(run_id, str) and run_id else None


def _in_words(pending: Mapping[str, Any]) -> bool:
    """Whether saying something answers this waiting question (the agents' own policy)."""
    return interaction_type_of(pending) in ANSWERED_BY_NEXT_MESSAGE


def _wire(answer: CardAnswer) -> dict[str, str | int]:
    """The holder's answer, as the chat's own card sends a decision.

    Args:
        answer: The answer.

    Returns:
        The structured decision: the card's id, the action, and what the action carries.
    """
    decision: dict[str, str | int] = {
        QUESTION_ID_KEY: answer.question_id,
        "action": answer.action.value,
    }
    if answer.action is CardAction.EDIT and answer.instructions:
        decision["modification_instructions"] = answer.instructions
    if answer.action is CardAction.SELECT and answer.option is not None:
        decision["selected_index"] = answer.option
    return decision


def _takes(pending: Mapping[str, Any], answer: CardAnswer) -> bool:
    """Whether the waiting card takes this answer, asked of the builder that will read it.

    Args:
        pending: The waiting question's record.
        answer: The holder's answer.

    Returns:
        True when the pair of the card's kind and the answer has a resume payload.
    """
    draft_id = first_action_request(pending).get(FIELD_DRAFT_ID)
    return (
        structured_resume_payload(
            interaction_type_of(pending),
            answer.action.value,
            draft_id if isinstance(draft_id, str) else None,
            modification_instructions=answer.instructions,
            selected_index=answer.option,
        )
        is not None
    )


def _answers(kind: str) -> tuple[CardAction, ...]:
    """The answers a card of this kind takes: each asked of the builder, fully given."""
    return tuple(
        action
        for action in CardAction
        if structured_resume_payload(
            kind, action.value, "draft", modification_instructions="how", selected_index=1
        )
        is not None
    )


def _request(
    turn: ResidentTurn, context: RunContext, target: ConversationRef, resumed: str | None
) -> StreamRequest:
    """The instruction a turn of the holder's runs as. Pure.

    Args:
        turn: What the holder says or answers.
        context: The account's run context.
        target: The discussion, as the door read it.
        resumed: The run a waiting question was asked on, when the turn answers it.

    Returns:
        The stream request: a spoken turn, run once, stoppable by the chat's Stop.
    """
    return StreamRequest(
        user_id=turn.user_id,
        prompt=turn.text,
        session_id=f"{RESIDENT_SESSION_PREFIX}{turn.user_id}",
        language=context.language,
        timezone=context.timezone,
        display_name=context.display_name,
        display_mode=RESPONSE_DISPLAY_MODE_MARKDOWN,
        timeout_seconds=unattended_turn_seconds(settings.resident_turn_timeout_seconds),
        max_attempts=1,
        retry_delay_seconds=0,
        run_id=resumed or generate_run_id(),
        execution_mode=context.execution_mode,
        spoken_by_person=True,
        memory_enabled=context.memory_enabled,
        journals_enabled=context.journals_enabled,
        psyche_enabled=context.psyche_enabled,
        original_run_id=resumed,
        resume_pending=resumed is not None,
        conversation_id=target.id,
        conversation_revision=target.revision,
        cancellable=True,
        hitl_decision=_wire(turn.answer) if turn.answer is not None else None,
    )


def _reading(result: RunResult, target: ConversationRef) -> TurnReading:
    """What the engine's result means to the holder. Pure.

    Args:
        result: How the engine settled the turn.
        target: The discussion the turn ran in.

    Returns:
        The reading; nothing that did not run is said to have run.
    """
    text = markdown_to_plain_text(result.text)
    run_id = result.admission.run_id if result.admission is not None else None
    match result.outcome:
        case RunOutcome.SUCCESS:
            return TurnReading(TurnOutcome.ANSWERED, text=text, run_id=run_id, ran=True)
        case RunOutcome.WAITING:
            # The engine also waits on a ticket's refusals; a turn of the holder's has
            # no ticket, so it waits on a question — and reads as answered otherwise.
            card = (
                _card_of_interrupt(target.id, result.interrupt)
                if result.interrupt is not None
                else None
            )
            outcome = TurnOutcome.ASKED if card is not None else TurnOutcome.ANSWERED
            return TurnReading(outcome, text=text, card=card, run_id=run_id, ran=True)
        case RunOutcome.BUSY:
            return TurnReading(TurnOutcome.BUSY)
        case RunOutcome.PENDING_QUESTION:
            return TurnReading(TurnOutcome.QUESTION_WAITS)
        case RunOutcome.QUOTA_BLOCKED:
            # A ceiling refused the turn before anything started.
            return TurnReading(TurnOutcome.FAILED, error_code=result.error_code)
        case RunOutcome.FAILED:
            return _failure(result, text, run_id)
        case _:
            assert_never(result.outcome)


def _failure(result: RunResult, text: str, run_id: str | None) -> TurnReading:
    """What a failed result means: stale, changed, never started, or started and failed.

    Args:
        result: The engine's FAILED result.
        text: What the turn said before it failed, as plain text.
        run_id: The run it was filed under.

    Returns:
        The reading. Only an admission that refused (no attempt was made) or the turn's
        own stale-decision verdict is read as « nothing ran ».
    """
    code = result.error_code
    if code == HITL_DECISION_STALE_ERROR_CODE:
        return TurnReading(TurnOutcome.STALE)
    if result.attempts > 0:
        return TurnReading(TurnOutcome.FAILED, text=text, run_id=run_id, error_code=code, ran=True)
    if code == ExecutionRevoked.__name__:
        return TurnReading(TurnOutcome.STALE)
    if code in _DISCUSSION_CHANGED:
        return TurnReading(TurnOutcome.CHANGED)
    return TurnReading(TurnOutcome.FAILED, error_code=code)


def _card_of_interrupt(conversation_id: UUID, interrupt: TurnInterrupt) -> WaitingCard:
    """The question a turn just stopped on, as the holder reads it."""
    return WaitingCard(
        conversation_id=conversation_id,
        question_id=interrupt.question_id,
        kind=interrupt.kind,
        question=markdown_to_plain_text(interrupt.question).strip(),
        drafts=interrupt.drafts,
        answers=_answers(interrupt.kind),
        in_words=interrupt.kind in ANSWERED_BY_NEXT_MESSAGE,
    )


def _card_of_pending(conversation_id: UUID, pending: Mapping[str, Any]) -> WaitingCard:
    """A question that waits in the store, as the holder reads it."""
    kind = interaction_type_of(pending)
    question_id = pending.get(QUESTION_ID_KEY)
    question = pending.get(GENERATED_QUESTION_KEY)
    return WaitingCard(
        conversation_id=conversation_id,
        question_id=question_id if isinstance(question_id, str) else "",
        kind=kind,
        question=markdown_to_plain_text(question if isinstance(question, str) else "").strip(),
        drafts=drafts_asked(first_action_request(pending)),
        answers=_answers(kind),
        in_words=kind in ANSWERED_BY_NEXT_MESSAGE,
    )


async def _waiting_in(target: ConversationRef) -> WaitingCard | None:
    """The question waiting in one discussion, read strictly.

    Args:
        target: The discussion.

    Returns:
        Its card, or None when nothing waits there.

    Raises:
        CacheError: The question store cannot be read.
    """
    pending = await hitl_pending.check_pending_hitl_uncached(
        str(target.runtime_id), raise_on_error=True
    )
    if not pending or not pending.get(FIELD_ACTION_REQUESTS):
        return None
    return _card_of_pending(target.id, pending)


async def _discussions(user_id: UUID) -> list[ConversationRef]:
    """Every active discussion of the account, the main one first, page after page.

    Args:
        user_id: The account.

    Returns:
        Their frozen targets; empty for an account that never spoke.
    """
    # By id: a discussion opened between two pages shifts them, and is read once.
    found: dict[UUID, ConversationRef] = {}
    read = 0
    async with get_db_context() as db:
        repository = ConversationCatalogueRepository(db)
        while True:
            rows, total = await repository.list_owned(
                user_id, limit=CONVERSATION_LIST_DEFAULT_LIMIT, offset=read
            )
            read += len(rows)
            for row in rows:
                found.setdefault(row.id, conversation_ref(row))
            if not rows or read >= total:
                return list(found.values())


async def _waiting(user_id: UUID) -> tuple[WaitingCard, ...]:
    """The question waiting in each of the account's discussions.

    One strict read per discussion, with no session open; a store that cannot be read is
    said, never read as « nothing waits ».

    Args:
        user_id: The account.

    Returns:
        The waiting cards, in the discussions' order.

    Raises:
        CacheError: The question store cannot be read.
    """
    cards: list[WaitingCard] = []
    for target in await _discussions(user_id):
        card = await _waiting_in(target)
        if card is not None:
            cards.append(card)
    return tuple(cards)


def build_resident_gateway() -> ResidentAssistantGateway:
    """The door the boot installs.

    Returns:
        The assistant's implementation of the resident's port.
    """
    return ResidentAssistantGateway(
        speak=_speak,
        waiting=_waiting,
        arrivals=arrivals,
        read=read_discussion,
        think=think,
    )
