"""Telling a run's outcome after the turn that asked for it (ADR-408).

A run that outlived its follower — the tool's wait ended, the person stopped
the turn, or the action restarted LIA itself — is closed by
``domains.devops.recovery``. Its outcome is then told HERE, once, where the run
was asked: an archived message in that discussion (Main when that generation
is gone), a live event for an open chat and a push for a closed one, through
the one notification door.

Two readers, two texts:

- the person reads the outcome in their language, the report WHOLE — drawn as
  what it is, Markdown from a host (``untrusted_markdown``) — and the commands
  that wait for their approval, exactly as they would run;
- a later turn's model reads a bounded account in technical English (the
  message's model view): the host's words inside the external-content
  envelope, under the budget one tool result may take.

It lives on the agents' side because it speaks the chat's vocabulary; the
``devops`` domain imports nothing from ``agents``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import structlog

from src.core.constants import DEVOPS_COMMAND_MAX_CHARS, DEVOPS_RUN_TASK_TYPE
from src.core.external_content import wrap_external_content
from src.core.i18n import normalize_language
from src.core.i18n_devops import get_failure_reason, get_late_delivery_phrases
from src.domains.agents.devops.outcome_text import commands_of, to_write_again, what_came_back
from src.domains.agents.drafts.card_spec import ReturnedAnswer
from src.domains.agents.nodes.draft_results_summary import answer_for_model
from src.domains.devops.models import DevOpsRun, DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.repository import DevOpsRunRepository, result_of
from src.domains.shared.markdown_literal import markdown_literal
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import SessionFactory
from src.infrastructure.llm.message_view import MODEL_VIEW_KEY, MODEL_VIEW_VERSION
from src.infrastructure.proactive.notification import (
    NotificationDispatcher,
    NotificationNotDelivered,
)

logger = structlog.get_logger(__name__)

#: What names a run's words in the external-content envelope.
_SOURCE_TYPE = "devops_run"


@dataclass(frozen=True, slots=True)
class LateMessage:
    """A run's outcome, as it is archived and pushed.

    Attributes:
        title: The push's title.
        content: What the person reads.
        metadata: The archived message's metadata, the model's view included.
    """

    title: str
    content: str
    metadata: dict[str, Any]


def _for_the_person(run: DevOpsRun, result: dict[str, Any], language: str | None) -> str:
    phrases = get_late_delivery_phrases(language)
    succeeded = run.status == DevOpsRunStatus.SUCCEEDED.value
    lead = phrases["succeeded" if succeeded else "failed"].format(
        server=markdown_literal(run.server)
    )
    if not succeeded:
        lead = f"{lead} {get_failure_reason(run.error_code, language)}"
    returned = what_came_back(result, language)
    return f"{lead}\n\n{returned}" if returned else lead


def _commands_listed(entries: list[dict[str, Any]], between: str, source: str) -> str:
    """Commands of a host, exactly as typed, inside the external-content envelope."""
    listed = between.join(str(entry.get("command", "")) for entry in entries)
    return wrap_external_content(listed, source, _SOURCE_TYPE)


def _refusals_for_the_model(result: dict[str, Any], source: str) -> list[str]:
    """What a later turn's model is to do with each kind of refused command."""
    parts: list[str] = []
    waiting = commands_of(result, approvable=True)
    if waiting:
        parts.append(
            "Commands the host refused that the administrator may approve, one per line, "
            "exactly as they must be passed to be approved:\n"
            + _commands_listed(waiting, "\n", source)
        )
    refused = commands_of(result, approvable=False)
    final = [entry for entry in refused if not to_write_again(entry)]
    if final:
        rules = ", ".join(sorted({str(entry.get("rule")) for entry in final}))
        parts.append(f"Commands refused for good, never to be proposed again (rules: {rules}).")
    again = [entry for entry in refused if to_write_again(entry)]
    if again:
        parts.append(
            "Commands to propose again in another form: an approval holds one line of at most "
            f"{DEVOPS_COMMAND_MAX_CHARS} characters, so each is to be given as its commands, one "
            "action per command:\n" + _commands_listed(again, "\n\n", source)
        )
    return parts


def _session_to_resume(run: DevOpsRun) -> UUID | None:
    """The CLI session a later call may continue, when the run left one on its host.

    A run's session is recorded BEFORE its host is asked, so its presence in the
    row proves nothing: only a run that succeeded, or whose CLI had attempted a
    command when it stopped, is known to have left it there. Told to resume a
    session nobody created, every later call would fail on it.
    """
    worked = run.status == DevOpsRunStatus.SUCCEEDED.value or (run.commands_count or 0) > 0
    return run.session_id if worked else None


def _for_the_model(run: DevOpsRun, result: dict[str, Any]) -> str:
    """The account a later turn's model reads: technical English, the host's words as data."""
    state = run.status if not run.error_code else f"{run.status} ({run.error_code})"
    source = str(run.id)
    session = _session_to_resume(run)
    resume = (
        f"CLI session to resume: {session}."
        if session is not None
        else "It left no CLI session to resume: a new call starts a new one."
    )
    parts = [
        f"Operations run {run.id} on server '{run.server}' ({run.kind}) ended after the turn "
        f"that asked for it: {state}. Its outcome was shown to the person. {resume}",
        *_refusals_for_the_model(result, source),
    ]
    report = str(result.get("report") or "").strip()
    if report:
        parts.append(answer_for_model(ReturnedAnswer(label="", text=report), source))
    return "\n\n".join(parts)


def late_message(run: DevOpsRun, language: str | None) -> LateMessage:
    """The message that tells a closed run's outcome.

    Args:
        run: The closed run.
        language: The person's language; the declared one when absent.

    Returns:
        What is archived and pushed.
    """
    result = result_of(run)
    return LateMessage(
        title=get_late_delivery_phrases(language)["title"],
        content=_for_the_person(run, result, language),
        metadata={
            "run_id": str(run.id),
            "server": run.server,
            MODEL_VIEW_KEY: {"version": MODEL_VIEW_VERSION, "content": _for_the_model(run, result)},
        },
    )


async def _tell(run_id: UUID, sessions: SessionFactory, dispatcher: NotificationDispatcher) -> bool:
    """Tell one closed run's outcome, then record that it was told."""
    async with sessions() as db:
        repository = DevOpsRunRepository(db)
        run = await repository.get_by_id(run_id)
        if run is None:
            return False
        user = await db.get(User, run.user_id)
        if run.kind == DevOpsRunKind.SELFTEST.value or user is None:
            # A self-test is read on the administration screen: nothing to tell in a discussion.
            await repository.mark_delivered(run_id)
            return False
        message = late_message(run, normalize_language(getattr(user, "language", None)))
        try:
            await dispatcher.dispatch(
                user=user,
                content=message.content,
                task_type=DEVOPS_RUN_TASK_TYPE,
                target_id=str(run.id),
                metadata=message.metadata,
                db=db,
                title=message.title,
                require_durable=True,
                origin=run.origin,
            )
        except NotificationNotDelivered:
            # Nothing the person finds later received it: it stays to be told.
            logger.warning("devops_run_not_told", run_id=str(run_id))
            return False
        await repository.mark_delivered(run_id)
    logger.info("devops_run_told", run_id=str(run_id), status=run.status)
    return True


async def tell_settled_runs(
    *,
    sessions: SessionFactory = get_db_context,
    dispatcher: NotificationDispatcher | None = None,
) -> int:
    """Tell every closed run whose outcome reached nobody yet.

    At least once: a run is recorded as told after its message was durably
    delivered, so a crash in between tells it again rather than never.

    Args:
        sessions: A short transaction, committed when it is left.
        dispatcher: The notification door; the application's by default.

    Returns:
        How many outcomes this pass told.
    """
    async with sessions() as db:
        waiting = await DevOpsRunRepository(db).settled_and_undelivered()
    door = dispatcher or NotificationDispatcher()
    told = 0
    for run_id in waiting:
        try:
            told += await _tell(run_id, sessions, door)
        except Exception:
            # One run's broken delivery must not starve the others; it is tried again.
            logger.exception("devops_run_tell_failed", run_id=str(run_id))
    return told


__all__ = ["LateMessage", "late_message", "tell_settled_runs"]
