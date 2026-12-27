"""An e-mail of the person's, run as their own turn (LIA's own mailbox, spec 2026-12-23 §6).

The precedent is a message from the person's own device (``external_turn_run.py``): one
``StreamRequest`` through ``stream_instruction``, the person's own words
(``spoken_by_person``), their mode and their preference flags, ONE attempt (a turn whose
outcome is unknown is never run again, ADR-221), stoppable by the chat's Stop, in Main.
Nobody waits on it, so it feeds no chat latency.

Two context variables say for the whole run that its answer leaves as an e-mail — a surface
that draws no card — and which e-mail started it; both are set inside the run's task and
reset whatever happens.

A busy account is said busy at once: the sweep leaves the e-mail for its next pass.

A mailbox turn runs in the account's Main discussion, which waits for one question at
most: :func:`question_waits` reads whether it still waits for the one a run asked, so a
reply by e-mail resumes a question only while it is the one waiting. It waits as long as
the engine keeps any pending question and no longer (:func:`question_wait_seconds`), and an
application act it asks has a validity of its own: the question's e-mail states the shorter
(:func:`answer_wait_seconds`), since an answer that comes after it confirms nothing.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from src.core.config import settings
from src.core.constants import LIA_MAILBOX_SESSION_PREFIX, RESPONSE_DISPLAY_MODE_MARKDOWN
from src.core.hitl_question import AskedDraft, confirmable_until
from src.domains.agents.api.hitl_pending import pending_run_id
from src.domains.agents.api.mailbox_scope import MailboxTurn, mailbox_turn_ctx
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.conversations.repository import ConversationRepository
from src.infrastructure.database.session import get_db_context
from src.infrastructure.scheduler.out_of_turn_run import (
    RunContext,
    RunResult,
    StreamRequest,
    stream_instruction,
    unattended_turn_seconds,
)

__all__ = [
    "MailboxTurnRequest",
    "answer_wait_seconds",
    "build_stream_request",
    "question_wait_seconds",
    "question_waits",
    "run_mailbox_turn",
]


@dataclass(frozen=True)
class MailboxTurnRequest:
    """One e-mail of the person's, read and ready to run.

    Attributes:
        user_id: The account.
        message_id: The e-mail's row in the mailbox's ledger.
        prompt: What the person said, as the turn reads it.
        context: Who the run belongs to, and how it answers them.
        run_id: The id everything the turn does is filed under: its caller settles a row
            and reads a cost by it.
        resumes_question: True when the e-mail answers the question that run asked; the
            turn then resumes it instead of starting.
        attachment_ids: The files the e-mail carried, stored as the chat stores an
            upload: the turn reads them beside the person's words.
    """

    user_id: UUID
    message_id: UUID
    prompt: str
    context: RunContext
    run_id: str
    resumes_question: bool
    attachment_ids: tuple[UUID, ...] = ()


def build_stream_request(request: MailboxTurnRequest) -> StreamRequest:
    """The instruction an e-mail runs as. Pure.

    Args:
        request: The e-mail, read.

    Returns:
        The stream request.
    """
    context = request.context
    return StreamRequest(
        user_id=request.user_id,
        prompt=request.prompt,
        session_id=f"{LIA_MAILBOX_SESSION_PREFIX}{request.user_id}",
        language=context.language,
        timezone=context.timezone,
        display_name=context.display_name,
        display_mode=RESPONSE_DISPLAY_MODE_MARKDOWN,
        timeout_seconds=unattended_turn_seconds(settings.lia_mailbox_run_timeout_seconds),
        max_attempts=1,
        retry_delay_seconds=0,
        run_id=request.run_id,
        execution_mode=context.execution_mode,
        spoken_by_person=True,
        memory_enabled=context.memory_enabled,
        journals_enabled=context.journals_enabled,
        psyche_enabled=context.psyche_enabled,
        original_run_id=request.run_id if request.resumes_question else None,
        resume_pending=request.resumes_question,
        cancellable=True,
        attachment_ids=request.attachment_ids,
    )


async def question_waits(user_id: UUID, run_id: str) -> bool:
    """Whether the account's discussion still waits for the question a run asked.

    Read BEFORE a reply resumes that question — never learnt from an attempt that
    failed: a turn is run once (ADR-221). No session is open while the question is read.

    Args:
        user_id: The account.
        run_id: The run that asked.

    Returns:
        True while that very question waits; False once it was answered elsewhere,
        replaced by another, or the account has no discussion.

    Raises:
        CacheError: The pending question cannot be read: unknown is never « none ».
    """
    async with get_db_context() as db:
        discussion = await ConversationRepository(db).get_active_for_user(user_id)
        runtime_id = str(discussion.runtime_id) if discussion is not None else None
    if runtime_id is None:
        return False
    return await pending_run_id(runtime_id) == run_id


def question_wait_seconds() -> int:
    """How long the discussion waits for a question it asked: the engine's own bound.

    The agents keep a pending question for that long and no longer — every store of them is
    built with this one setting (``test_mailbox_question_wait.py``) —, so what a question's
    e-mail says of its wait is read here, never written beside it.

    Returns:
        The wait, in seconds.
    """
    return settings.hitl_pending_data_ttl_seconds


def answer_wait_seconds(drafts: Iterable[AskedDraft], *, now: datetime) -> int:
    """How long an answer can still confirm what a question asks, for its e-mail to state.

    The shorter of two bounds: how long the discussion keeps the question
    (:func:`question_wait_seconds`), and until when what it asks can be confirmed — which an
    application act states on its card, in the same e-mail: the two never disagree. A minute
    begun is counted whole: the seconds a turn took to ask are no shorter wait.

    Args:
        drafts: What the question asks to confirm; empty when it asks no act.
        now: The instant the e-mail is written.

    Returns:
        The wait, in seconds; zero once what is asked can no longer be confirmed.
    """
    wait = question_wait_seconds()
    until = confirmable_until(drafts)
    if until is None:
        return wait
    left = timedelta(minutes=math.ceil((until - now) / timedelta(minutes=1)))
    return max(0, min(wait, int(left.total_seconds())))


async def run_mailbox_turn(request: MailboxTurnRequest) -> RunResult:
    """Run an e-mail as the person's own turn.

    Args:
        request: The e-mail, read.

    Returns:
        How the turn ended; ``BUSY`` when the account is answering something else.
    """
    surface = answer_surface_ctx.set(AnswerSurface.EMAIL)
    turn = mailbox_turn_ctx.set(MailboxTurn(message_id=request.message_id))
    try:
        return await stream_instruction(build_stream_request(request))
    finally:
        mailbox_turn_ctx.reset(turn)
        answer_surface_ctx.reset(surface)
