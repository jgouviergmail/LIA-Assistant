"""An e-mail of the person's runs as their own turn: one attempt, stoppable, answered by e-mail."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import LIA_MAILBOX_SESSION_PREFIX, RESPONSE_DISPLAY_MODE_MARKDOWN
from src.domains.agents.api.mailbox_scope import current_mailbox_turn
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface, renders_markup
from src.infrastructure.scheduler import mailbox_turn_run
from src.infrastructure.scheduler.mailbox_turn_run import (
    MailboxTurnRequest,
    build_stream_request,
    run_mailbox_turn,
)
from src.infrastructure.scheduler.out_of_turn_run import (
    RunContext,
    RunOutcome,
    RunResult,
    StreamRequest,
    unattended_turn_seconds,
)

pytestmark = pytest.mark.unit


def _request(**overrides: Any) -> MailboxTurnRequest:
    base: dict[str, Any] = {
        "user_id": uuid4(),
        "message_id": uuid4(),
        "prompt": "Courses\n\nPeux-tu ajouter du lait à ma liste ?",
        "context": RunContext(
            user=SimpleNamespace(),
            language="fr",
            timezone="Europe/Paris",
            display_name="Alice",
            display_mode="html_cards",
            execution_mode="react",
            memory_enabled=True,
            journals_enabled=False,
            psyche_enabled=True,
        ),
        "run_id": "run-1",
        "resumes_question": False,
    }
    base.update(overrides)
    return MailboxTurnRequest(**base)


# --- the instruction -------------------------------------------------------------------


def test_it_is_the_persons_own_turn_once_stoppable_and_nobody_waits() -> None:
    request = _request()

    built = build_stream_request(request)

    assert (built.user_id, built.prompt) == (request.user_id, request.prompt)
    assert built.spoken_by_person and built.cancellable and not built.person_waiting
    # A turn whose outcome is unknown is never run again.
    assert (built.max_attempts, built.retry_delay_seconds) == (1, 0)
    # The answer is rendered for a mail client from Markdown: never the chat's cards.
    assert built.display_mode == RESPONSE_DISPLAY_MODE_MARKDOWN
    # The person's OWN mode and switches: a message they wrote gets what one they typed gets.
    assert built.execution_mode == "react"
    assert (built.memory_enabled, built.journals_enabled, built.psyche_enabled) == (
        True,
        False,
        True,
    )
    assert (built.language, built.timezone, built.display_name) == ("fr", "Europe/Paris", "Alice")
    assert built.session_id == f"{LIA_MAILBOX_SESSION_PREFIX}{request.user_id}"
    assert built.timeout_seconds == unattended_turn_seconds(
        settings.lia_mailbox_run_timeout_seconds
    )
    # Main, and no out-of-turn origin: its rows are shown in the chat.
    assert built.conversation_id is None and built.origin is None


def test_a_new_message_runs_under_the_id_it_was_given_and_answers_no_question() -> None:
    built = build_stream_request(_request(run_id="run-7"))

    assert built.run_id == "run-7"
    assert built.original_run_id is None and not built.resume_pending


def test_a_reply_bound_to_a_question_resumes_that_run() -> None:
    built = build_stream_request(_request(run_id="run-1", resumes_question=True))

    # A question and its answer share one id, their accounting too.
    assert built.resume_pending and built.original_run_id == "run-1" == built.run_id


def test_the_files_the_email_carried_travel_with_its_words() -> None:
    files = (uuid4(), uuid4())

    assert build_stream_request(_request(attachment_ids=files)).attachment_ids == files
    # An e-mail that is only its words carries none.
    assert build_stream_request(_request()).attachment_ids == ()


# --- the run ---------------------------------------------------------------------------

Drive = Callable[..., Awaitable[RunResult]]


def _driven(
    monkeypatch: pytest.MonkeyPatch, *outcomes: RunOutcome | BaseException
) -> list[dict[str, Any]]:
    """Replace the engine: it records what the run published, then ends as scripted."""
    script = list(outcomes)
    calls: list[dict[str, Any]] = []

    async def drive(request: StreamRequest, **_: Any) -> RunResult:
        turn = current_mailbox_turn()
        calls.append(
            {
                "request": request,
                "surface": answer_surface(),
                "draws_markup": renders_markup(),
                "message_id": turn.message_id if turn is not None else None,
            }
        )
        ending = script.pop(0)
        if isinstance(ending, BaseException):
            raise ending
        return RunResult(outcome=ending, text="Fait.")

    monkeypatch.setattr(mailbox_turn_run, "stream_instruction", drive)
    return calls


async def test_the_run_says_its_surface_and_its_email_then_both_are_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _driven(monkeypatch, RunOutcome.SUCCESS)
    request = _request()

    result = await run_mailbox_turn(request)

    assert (result.outcome, result.text) == (RunOutcome.SUCCESS, "Fait.")
    (seen,) = calls
    assert seen["request"] == build_stream_request(request)
    assert seen["surface"] is AnswerSurface.EMAIL and seen["draws_markup"] is False
    assert seen["message_id"] == request.message_id
    assert answer_surface() is None and current_mailbox_turn() is None


@pytest.mark.parametrize("ending", [asyncio.CancelledError(), RuntimeError("engine")])
async def test_both_are_reset_whatever_ends_the_run(
    monkeypatch: pytest.MonkeyPatch, ending: BaseException
) -> None:
    _driven(monkeypatch, ending)

    with pytest.raises(type(ending)):
        await run_mailbox_turn(_request())

    assert answer_surface() is None and current_mailbox_turn() is None


async def test_a_busy_account_is_said_busy_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _driven(monkeypatch, RunOutcome.BUSY, RunOutcome.SUCCESS)

    result = await run_mailbox_turn(_request())

    # No waiting here: the sweep leaves the message for its next pass.
    assert result.outcome is RunOutcome.BUSY and len(calls) == 1
