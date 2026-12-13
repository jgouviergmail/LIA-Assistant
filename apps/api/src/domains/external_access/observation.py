"""Where a device's request stands, said from what LIA recorded, never from a copy of it.

Two derivations, one vocabulary (``views.TurnStatus``): :func:`view_from_result` reads a run that
settled while the device waited; :func:`derive_turn_status` reads the recorded facts once the
wait has elapsed (:func:`collect_turn_facts`). An agreement test holds them to the same status
for every scenario. Nothing recorded that can say is ``UNKNOWN``, never read as a success.

The facts are read on short sessions, none held across the device's wait (ADR-304).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

from fastapi import status

from src.core.config import settings
from src.core.constants import (
    CHAT_DISCUSSION_LINK_TEMPLATE,
    EXTERNAL_ACCESS_BUSY_RETRY_AFTER_SECONDS,
)
from src.core.conversation_execution import ExecutionPhase, RunBusy, RunEnd
from src.core.conversation_target import ConversationKind
from src.core.field_names import FIELD_RUN_ID
from src.core.hitl_question import (
    AskedDraft,
    drafts_asked,
    first_action_request,
    interaction_type_of,
)
from src.core.i18n import normalize_language
from src.core.i18n_external_access import external_access_sentence
from src.core.i18n_types import frontend_language_code
from src.core.stream_codes import RUN_STOPPED_ERROR_CODE
from src.domains.agents.display.answer_text import answer_plain_text
from src.domains.agents.services.hitl.question_kinds import ANSWERED_BY_NEXT_MESSAGE
from src.domains.conversations.catalogue_repository import ConversationCatalogueRepository
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.conversations.run_answers import latest_row_of_run
from src.domains.external_access import errors
from src.domains.external_access.concise import concise_confirmation
from src.domains.external_access.handles import RequestHandle
from src.domains.external_access.views import DiscussionView, TurnStatus, TurnView
from src.infrastructure.database.session import get_db_context
from src.infrastructure.scheduler.out_of_turn_run import RunOutcome, RunResult

#: The codes an UNKNOWN or FAILED status carries.
DISCUSSION_RESET: Final = "discussion_reset"
RECOVERING: Final = "recovering"
INTERRUPTED: Final = "interrupted"
NOT_STARTED: Final = "not_started"
NO_ANSWER_RECORDED: Final = "no_answer_recorded"
END_NOT_DECLARED: Final = "end_not_declared"
NOT_FOUND: Final = "not_found"
#: A failure no closer code describes; the engine logged its own.
RUN_FAILED: Final = "failed"
#: How long a device waits before asking again when the question store cannot be read.
_UNAVAILABLE_RETRY_SECONDS: Final = 60


@dataclass(frozen=True, slots=True)
class RowFacts:
    """The latest visible row a run wrote since the request was issued."""

    content: str
    is_question: bool
    interrupted: bool


@dataclass(frozen=True, slots=True)
class TurnFacts:
    """What LIA recorded about one request's run."""

    discussion: DiscussionView
    revision_now: int | None
    active: RunBusy | None
    latest_closed: bool
    latest_end: RunEnd | None
    pending: Mapping[str, Any] | None
    row: RowFacts | None


def confirm_url(discussion: DiscussionView, language: str) -> str:
    """Where a confirmation waits: the discussion, in the app, in the person's language.

    Args:
        discussion: The discussion the question waits in.
        language: The person's language.

    Returns:
        The absolute link.
    """
    lng = frontend_language_code(normalize_language(language))
    path = CHAT_DISCUSSION_LINK_TEMPLATE.format(conversation_id=discussion.id)
    return f"{settings.frontend_url.rstrip('/')}/{lng}{path}"


def _waits_in_the_app(kind: str) -> bool:
    return kind not in ANSWERED_BY_NEXT_MESSAGE


def _confirmation_text(
    question: str, url: str, *, language: str, concise: bool, drafts: Sequence[AskedDraft]
) -> str:
    """What a device reads of a confirmation waiting in the app.

    The question as archived (the card, then the model's question) and the app's link; for a key
    asking for concise answers, the acts waiting in one line (``concise``), the link left to the
    view: a device that may read aloud says neither a card nor an address.
    """
    if concise:
        return concise_confirmation(drafts, language)
    head = answer_plain_text(question) or external_access_sentence("question_pending", language)
    return f"{head}\n\n{external_access_sentence('confirm_line', language, url=url)}"


def _question(
    *,
    kind: str,
    question: str,
    request: str | None,
    discussion: DiscussionView,
    language: str,
    concise: bool = False,
    drafts: Sequence[AskedDraft] = (),
) -> TurnView:
    if not _waits_in_the_app(kind):
        text = answer_plain_text(question) or external_access_sentence("question_pending", language)
        return TurnView(
            status=TurnStatus.QUESTION, request=request, discussion=discussion, text=text
        )
    url = confirm_url(discussion, language)
    return TurnView(
        status=TurnStatus.QUESTION,
        request=request,
        discussion=discussion,
        text=_confirmation_text(question, url, language=language, concise=concise, drafts=drafts),
        confirm_url=url,
    )


def _failed(
    code: str, *, partial: str, request: str | None, discussion: DiscussionView, language: str
) -> TurnView:
    key = (
        "failed_ceiling"
        if code in errors.CEILING_CODES
        else {INTERRUPTED: "failed_interrupted", NOT_STARTED: "failed_not_started"}.get(
            code, "failed"
        )
    )
    sentence = external_access_sentence(key, language)
    shown = answer_plain_text(partial)
    return TurnView(
        status=TurnStatus.FAILED,
        request=request,
        discussion=discussion,
        text=f"{shown}\n\n{sentence}" if shown else sentence,
        error_code=code,
    )


def _unknown(
    code: str, *, request: str | None, discussion: DiscussionView, language: str
) -> TurnView:
    return TurnView(
        status=TurnStatus.UNKNOWN,
        request=request,
        discussion=discussion,
        text=external_access_sentence("unknown", language),
        error_code=code,
    )


def running_view(*, request: str | None, discussion: DiscussionView, language: str) -> TurnView:
    """A request whose run still works.

    Args:
        request: The sealed handle.
        discussion: Its discussion.
        language: The person's language.

    Returns:
        The ``RUNNING`` view.
    """
    return TurnView(
        status=TurnStatus.RUNNING,
        request=request,
        discussion=discussion,
        text=external_access_sentence("running", language),
    )


def busy_view(*, discussion: DiscussionView, language: str) -> TurnView:
    """An account busy with another run: nothing ran, ask again later.

    Args:
        discussion: The discussion the request named.
        language: The person's language.

    Returns:
        The ``BUSY`` view, with no handle.
    """
    seconds = EXTERNAL_ACCESS_BUSY_RETRY_AFTER_SECONDS
    return TurnView(
        status=TurnStatus.BUSY,
        request=None,
        discussion=discussion,
        text=external_access_sentence("busy", language, seconds=seconds),
        retry_after_seconds=seconds,
    )


def question_pending_view(
    *,
    question: str,
    discussion: DiscussionView,
    language: str,
    concise: bool = False,
    drafts: Sequence[AskedDraft] = (),
) -> TurnView:
    """A confirmation already waits in the discussion: nothing runs, the app answers it.

    Args:
        question: The question waiting, as archived; empty when unknown.
        discussion: Its discussion.
        language: The person's language.
        concise: Whether the key asks for concise answers.
        drafts: The drafts the waiting question asks to confirm, when known.

    Returns:
        The ``QUESTION_PENDING`` view, with the app's link.
    """
    url = confirm_url(discussion, language)
    return TurnView(
        status=TurnStatus.QUESTION_PENDING,
        request=None,
        discussion=discussion,
        text=_confirmation_text(question, url, language=language, concise=concise, drafts=drafts),
        confirm_url=url,
    )


# --- From a settled run --------------------------------------------------------------------


def view_from_result(
    result: RunResult,
    *,
    request: str | None,
    discussion: DiscussionView,
    language: str,
    concise: bool = False,
) -> TurnView:
    """The view of a run that settled while the device waited.

    Args:
        result: How the run ended.
        request: The sealed handle.
        discussion: Its discussion.
        language: The person's language.
        concise: Whether the key asks for concise answers.

    Returns:
        The view; a stop is ``FAILED`` ``interrupted``, a ceiling ``REFUSED``.
    """
    outcome = result.outcome
    if outcome is RunOutcome.SUCCESS:
        return TurnView(
            status=TurnStatus.ANSWERED,
            request=request,
            discussion=discussion,
            text=answer_plain_text(result.text),
        )
    if outcome is RunOutcome.WAITING and result.interrupt is not None:
        return _question(
            kind=result.interrupt.kind,
            question=result.interrupt.question,
            request=request,
            discussion=discussion,
            language=language,
            concise=concise,
            drafts=result.interrupt.drafts,
        )
    if outcome is RunOutcome.BUSY:
        return busy_view(discussion=discussion, language=language)
    if outcome is RunOutcome.PENDING_QUESTION:
        return question_pending_view(
            question="", discussion=discussion, language=language, concise=concise
        )
    if outcome is RunOutcome.QUOTA_BLOCKED:
        return TurnView(
            status=TurnStatus.REFUSED,
            request=request,
            discussion=discussion,
            text=external_access_sentence("refused", language),
            error_code=errors.ceiling_code(result.error_code),
        )
    return _failed(
        _door_failure_code(result.error_code),
        partial=result.text,
        request=request,
        discussion=discussion,
        language=language,
    )


def _door_failure_code(engine_code: str | None) -> str:
    """A run's failure in the door's closed vocabulary, never an engine's exception name."""
    if engine_code == RUN_STOPPED_ERROR_CODE:
        return INTERRUPTED
    if engine_code in errors.CEILING_CODES:
        return engine_code
    return RUN_FAILED


# --- From recorded facts -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Reading:
    facts: TurnFacts
    handle: RequestHandle
    request: str
    language: str
    concise: bool


def _reset(reading: _Reading) -> TurnView | None:
    if reading.facts.revision_now == reading.handle.revision:
        return None
    return _unknown(
        DISCUSSION_RESET,
        request=reading.request,
        discussion=reading.facts.discussion,
        language=reading.language,
    )


def _active(reading: _Reading) -> TurnView | None:
    active = reading.facts.active
    if active is None:
        return None
    if active.phase is ExecutionPhase.RECOVERING:
        return _unknown(
            RECOVERING,
            request=reading.request,
            discussion=reading.facts.discussion,
            language=reading.language,
        )
    return running_view(
        request=reading.request, discussion=reading.facts.discussion, language=reading.language
    )


def _pending(reading: _Reading) -> TurnView | None:
    pending = reading.facts.pending
    if pending is None:
        return None
    row = reading.facts.row
    return _question(
        kind=interaction_type_of(pending),
        question=row.content if row is not None and row.is_question else "",
        request=reading.request,
        discussion=reading.facts.discussion,
        language=reading.language,
        concise=reading.concise,
        drafts=drafts_asked(first_action_request(pending)),
    )


def _answer(reading: _Reading) -> TurnView | None:
    row = reading.facts.row
    if row is None or row.is_question:
        return None
    if row.interrupted:
        return _failed(
            INTERRUPTED,
            partial=row.content,
            request=reading.request,
            discussion=reading.facts.discussion,
            language=reading.language,
        )
    return TurnView(
        status=TurnStatus.ANSWERED,
        request=reading.request,
        discussion=reading.facts.discussion,
        text=answer_plain_text(row.content),
    )


def _closed(reading: _Reading) -> TurnView | None:
    if not reading.facts.latest_closed:
        return None
    end = reading.facts.latest_end
    common = {
        "request": reading.request,
        "discussion": reading.facts.discussion,
        "language": reading.language,
    }
    if end is RunEnd.INTERRUPTED:
        return _failed(INTERRUPTED, partial="", **common)  # type: ignore[arg-type]
    if end is RunEnd.UNSTARTED:
        return _failed(NOT_STARTED, partial="", **common)  # type: ignore[arg-type]
    if end is RunEnd.NORMAL:
        return _unknown(NO_ANSWER_RECORDED, **common)  # type: ignore[arg-type]
    return _unknown(END_NOT_DECLARED, **common)  # type: ignore[arg-type]


#: The status table, in order: the first rule that answers decides.
_RULES: Final[tuple[Callable[[_Reading], TurnView | None], ...]] = (
    _reset,
    _active,
    _pending,
    _answer,
    _closed,
)


def derive_turn_status(
    facts: TurnFacts,
    handle: RequestHandle,
    *,
    request: str,
    language: str,
    concise: bool = False,
) -> TurnView:
    """Where a request stands, read from what LIA recorded. Pure.

    Args:
        facts: What :func:`collect_turn_facts` read.
        handle: What the request's handle names.
        request: The sealed handle, given back to the device.
        language: The person's language.
        concise: Whether the key asks for concise answers.

    Returns:
        The view; ``UNKNOWN`` with its code when nothing recorded can say.
    """
    reading = _Reading(
        facts=facts, handle=handle, request=request, language=language, concise=concise
    )
    for rule in _RULES:
        view = rule(reading)
        if view is not None:
            return view
    return _unknown(NOT_FOUND, request=request, discussion=facts.discussion, language=language)


async def collect_turn_facts(handle: RequestHandle) -> TurnFacts:
    """Read what LIA recorded about a request's run, on short sessions.

    Args:
        handle: What the request's handle names.

    Returns:
        The facts.

    Raises:
        BaseAPIException: 503 when the pending-question store cannot be read (a failure is
            said, never read as « no question »).
    """
    async with get_db_context() as db:
        conversation = await ConversationCatalogueRepository(db).get_owned(
            handle.user_id, handle.conversation_id
        )
        executions = ConversationExecutionRepository(db)
        snapshot = await executions.snapshot_for_owner(handle.user_id)
        closed = await executions.latest_closed_for_run(handle.user_id, handle.run_id)
        message = await latest_row_of_run(
            db,
            conversation_id=handle.conversation_id,
            run_id=handle.run_id,
            since=handle.issued_at,
        )
        # Read inside the session: the rows expire at its commit.
        if conversation is None:
            discussion = DiscussionView(
                id=handle.conversation_id, kind=ConversationKind.SECONDARY, title=None
            )
            revision_now, runtime_id = None, None
        else:
            titled = conversation.kind == ConversationKind.SECONDARY and not conversation.title_auto
            discussion = DiscussionView(
                id=conversation.id,
                kind=conversation.kind,
                title=conversation.title if titled else None,
            )
            revision_now, runtime_id = conversation.revision, str(conversation.runtime_id)
        active = (
            snapshot.busy
            if snapshot is not None and snapshot.busy.run_id == handle.run_id
            else None
        )
        latest_end = closed.end_state if closed is not None else None
        metadata = (message.message_metadata or {}) if message is not None else {}
        row = (
            RowFacts(
                content=message.content,
                is_question=bool(metadata.get("hitl_question")),
                interrupted=bool(metadata.get("interrupted")),
            )
            if message is not None
            else None
        )
    pending = await _pending_of(runtime_id, handle) if revision_now == handle.revision else None
    return TurnFacts(
        discussion=discussion,
        revision_now=revision_now,
        active=active,
        latest_closed=closed is not None,
        latest_end=latest_end,
        pending=pending,
        row=row,
    )


async def _pending_of(runtime_id: str | None, handle: RequestHandle) -> Mapping[str, Any] | None:
    from src.domains.agents.api.hitl_pending import check_pending_hitl_uncached

    if runtime_id is None:
        return None
    try:
        record = await check_pending_hitl_uncached(runtime_id, raise_on_error=True)
    except Exception:  # noqa: BLE001 — an unreadable store is said, never read as « none »
        errors.raise_external_access_refused(
            errors.ADMISSION_UNAVAILABLE,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            headers={"Retry-After": str(_UNAVAILABLE_RETRY_SECONDS)},
        )
    if record and record.get(FIELD_RUN_ID) == handle.run_id:
        return record
    return None


async def pending_question_text(conversation_id: UUID, run_id: str) -> str:
    """The question a pending run asked, as the discussion archived it.

    Args:
        conversation_id: The discussion the question waits in.
        run_id: The pending run.

    Returns:
        The question's text, or an empty string when none can be read.
    """
    if not run_id:
        return ""
    async with get_db_context() as db:
        message = await latest_row_of_run(
            db, conversation_id=conversation_id, run_id=run_id, since=None
        )
        if message is None or not (message.message_metadata or {}).get("hitl_question"):
            return ""
        return message.content
