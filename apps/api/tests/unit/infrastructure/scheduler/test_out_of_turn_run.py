"""One engine for « LIA runs an instruction out of turn » (ADR-276).

Three pieces were identical in the routine executor and would have been
identical again in the workboard runner: resolving the person's context,
asking whether their thread already holds an unanswered question, and driving
``stream_chat_response`` with a timeout and a retry policy. They are extracted
here, and this file is what says what each of them promises.

The retry loop is where the subtlety lives, and every assertion below is a
defect the routine path already paid for:

- a **``content_replacement`` chunk REPLACES** the accumulated tokens rather
  than appending to them — the post-processed content (HTML cards, photo
  injection, psyche-tag cleanup) arrives after the deltas, and accumulating
  only tokens built the notification from the pre-post-processing text;
- a **HITL interrupt is not retryable** — attempting it again asks a question
  nobody answered the first time;
- **a fresh session id per attempt**, because attempt 1 may have half-run the
  graph and attempt 2 must not resume a broken checkpoint.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.config import settings
from src.core.conversation_execution import AdmissionsClosed, RunAdmission
from src.core.hitl_question import AskedDraft
from src.core.i18n import resolve_language
from src.domains.agents.api.run_origin import RunOrigin, current_origin
from src.domains.agents.services.streaming.latency_sli import a_person_is_waiting
from src.infrastructure.scheduler.out_of_turn_run import (
    RunOutcome,
    StreamRequest,
    _run_acted,
    clear_question_of_run,
    resolve_run_context,
    stream_instruction,
)
from tests.fixtures.instruction_runtime import instruction_runtime

pytestmark = pytest.mark.unit

_ENGINE = "src.infrastructure.scheduler.out_of_turn_run"

USER = uuid.uuid4()


@pytest.fixture(autouse=True)
def runtime() -> Iterator[RunAdmission]:
    """Reader tests substitute infrastructure; real admission has integration contracts."""
    with instruction_runtime(USER) as admission:
        yield admission


def _chunk(
    chunk_type: str, content: Any = None, metadata: dict[str, Any] | None = None
) -> SimpleNamespace:
    return SimpleNamespace(type=chunk_type, content=content, metadata=metadata)


def _asked(*, kind: str = "draft_critique", **request: Any) -> list[SimpleNamespace]:
    """The three chunks the stream emits when the turn stops on a question."""
    return [
        _chunk(
            "hitl_interrupt_metadata",
            "",
            {"message_id": "m-1", "action_requests": [{"type": kind, **request}]},
        ),
        _chunk("hitl_question_token", "Je "),
        _chunk("hitl_question_token", "supprime ?"),
        _chunk(
            "hitl_interrupt_complete",
            "",
            {"message_id": "m-1", "generated_question": "Je supprime « the archive » ?"},
        ),
    ]


def _request(**overrides: Any) -> StreamRequest:
    base: dict[str, Any] = {
        "user_id": USER,
        "prompt": "Do the thing",
        "session_id": "wb_ticket_1",
        "language": "fr",
        "timezone": "Europe/Paris",
        "display_name": "Alice",
        "display_mode": "cards",
        "timeout_seconds": 30,
        "max_attempts": 2,
        "retry_delay_seconds": 0,
    }
    base.update(overrides)
    return StreamRequest(**base)


def _service_yielding(*chunk_batches: list[SimpleNamespace]) -> MagicMock:
    """An AgentService whose successive calls yield the given chunk batches."""
    calls: list[dict[str, Any]] = []

    def stream(**kwargs: Any) -> Any:
        calls.append(kwargs)
        batch = chunk_batches[min(len(calls) - 1, len(chunk_batches) - 1)]

        async def generator() -> Any:
            for chunk in batch:
                yield chunk

        return generator()

    service = MagicMock()
    service.stream_chat_response = MagicMock(side_effect=stream)
    service.calls = calls
    return service


class TestResolvingWhoTheRunBelongsTo:
    async def test_an_unknown_account_has_no_context(self) -> None:
        service = MagicMock()
        service.get_user_by_id = AsyncMock(return_value=None)
        with patch("src.domains.users.service.UserService", return_value=service):
            assert await resolve_run_context(MagicMock(), USER) is None

    async def test_an_inactive_account_has_no_context(self) -> None:
        """A deleted account is inactive too — this is the same guard."""
        service = MagicMock()
        service.get_user_by_id = AsyncMock(
            return_value=SimpleNamespace(is_active=False, language="fr")
        )
        with patch("src.domains.users.service.UserService", return_value=service):
            assert await resolve_run_context(MagicMock(), USER) is None

    async def test_it_resolves_the_preferences_the_run_will_answer_in(self) -> None:
        user = SimpleNamespace(
            is_active=True,
            language="de",
            timezone="Europe/Berlin",
            full_name="Alice Martin",
            email="alice@example.test",
            response_display_mode="html",
        )
        service = MagicMock()
        service.get_user_by_id = AsyncMock(return_value=user)
        with patch("src.domains.users.service.UserService", return_value=service):
            context = await resolve_run_context(MagicMock(), USER)
        assert context is not None
        assert context.language == "de"
        assert context.timezone == "Europe/Berlin"
        assert context.display_mode == "html"
        assert context.user is user

    async def test_missing_preferences_fall_back_to_the_deployment_defaults(self) -> None:
        user = SimpleNamespace(
            is_active=True,
            language=None,
            timezone=None,
            full_name=None,
            email="alice@example.test",
            response_display_mode=None,
        )
        service = MagicMock()
        service.get_user_by_id = AsyncMock(return_value=user)
        with patch("src.domains.users.service.UserService", return_value=service):
            context = await resolve_run_context(MagicMock(), USER)
        assert context is not None
        assert context.language
        assert context.timezone
        assert context.display_mode == "cards"


class TestPendingQuestionAdmission:
    """A blind or occupied question never becomes a new model turn."""

    async def test_a_pending_question_starts_no_model(self) -> None:
        service = _service_yielding([_chunk("token", "Must not run")])
        with (
            patch(
                "src.domains.agents.api.hitl_pending.check_pending_hitl_uncached",
                AsyncMock(
                    return_value={
                        "run_id": "question",
                        "action_requests": [{"type": "clarification"}],
                    }
                ),
            ),
            patch("src.domains.agents.api.service.AgentService", return_value=service),
        ):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.PENDING_QUESTION and result.attempts == 0
        service.stream_chat_response.assert_not_called()

    async def test_an_unreadable_question_starts_no_model(self) -> None:
        service = _service_yielding([_chunk("token", "Must not run")])
        with (
            patch(
                "src.domains.agents.api.hitl_pending.check_pending_hitl_uncached",
                AsyncMock(side_effect=ConnectionError("Redis unavailable")),
            ),
            patch("src.domains.agents.api.service.AgentService", return_value=service),
        ):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.FAILED and result.attempts == 0
        service.stream_chat_response.assert_not_called()


class TestAWorkerThatIsStopping:
    """Its shutdown drain admits nothing more (ADR-117 amendment 2026-12-04)."""

    async def test_a_closed_admission_is_busy_never_a_failure(self) -> None:
        """Like an occupied account, the run is for later: no model, no failure recorded."""
        service = _service_yielding([_chunk("token", "Must not run")])

        def closed(*_args: Any, **_kwargs: Any) -> Any:
            raise AdmissionsClosed()

        with (
            patch("src.domains.agents.api.internal_admission.execution_for_turn", closed),
            patch("src.domains.agents.api.service.AgentService", return_value=service),
        ):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.BUSY and result.attempts == 0
        service.stream_chat_response.assert_not_called()


class TestDrivingTheTurn:
    async def test_it_returns_the_streamed_answer(self) -> None:
        service = _service_yielding([_chunk("token", "Bon"), _chunk("token", "jour")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.SUCCESS
        assert result.text == "Bonjour"
        assert result.attempts == 1

    async def test_a_content_replacement_replaces_the_tokens(self) -> None:
        """The post-processed content arrives AFTER the deltas and supersedes
        them; appending would ship the pre-post-processing text."""
        service = _service_yielding(
            [
                _chunk("token", "raw"),
                _chunk("content_replacement", "<div class='lia-response'>final</div>"),
            ]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.text == "<div class='lia-response'>final</div>"

    async def test_the_run_is_automated_and_its_plan_pre_approved(self) -> None:
        """Nobody is there to approve a plan; the pipeline must not wait."""
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())
        kwargs = service.calls[0]
        assert kwargs["is_automated_source"] is True
        assert kwargs["auto_approve_plan"] is True

    async def test_the_turn_runs_in_pipeline_mode(self) -> None:
        """ReAct interrupts BEFORE its own gate on every mutation, so a run
        nobody is watching would die on a question instead of being refused one
        (ADR-276 D5). The engine passes no execution mode at all — the service's
        default IS pipeline — and this pins that: the day a caller starts
        forwarding the person's preference, an unattended run would inherit it.
        """
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())
        assert service.calls[0].get("user_execution_mode", "pipeline") == "pipeline"

    async def test_the_run_id_travels_when_the_caller_owns_a_row(self) -> None:
        """A caller with a row to settle files everything under ONE id: the
        three registers, the token logs, the hidden rows and the ticket."""
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request(run_id="run-42"))
        assert service.calls[0]["run_id"] == "run-42"

    async def test_every_attempt_of_one_run_shares_its_id(self) -> None:
        """The ticket paid for both attempts; the cost aggregate must find
        them both."""
        service = MagicMock()
        attempts: list[dict[str, Any]] = []

        def stream(**kwargs: Any) -> Any:
            attempts.append(kwargs)

            async def generator() -> Any:
                if len(attempts) == 1:
                    raise ConnectionError("provider blinked")
                yield _chunk("token", "ok")

            return generator()

        service.stream_chat_response = MagicMock(side_effect=stream)
        with (
            patch("src.domains.agents.api.service.AgentService", return_value=service),
            # The first attempt acted on nothing, so the retry is safe (point 20).
            patch(f"{_ENGINE}._run_acted", AsyncMock(return_value=False)),
        ):
            await stream_instruction(_request(run_id="run-42"))
        assert [call["run_id"] for call in attempts] == ["run-42", "run-42"]

    async def test_a_caller_with_no_row_gets_the_admitted_run_id(self) -> None:
        """The authority owns the correlation before any graph attempt starts."""
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())
        assert service.calls[0]["run_id"] == service.calls[0]["admission"].run_id

    async def test_a_hitl_interrupt_settles_as_waiting_without_retrying(self) -> None:
        """Asking again a question nobody answered is not a retry."""
        service = _service_yielding(_asked(kind="clarification"))
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.WAITING
        assert result.attempts == 1
        assert len(service.calls) == 1


class TestAQuestionIsReadFromTheStream:
    """The stream never carries a bare ``hitl_interrupt`` chunk. Measured
    2026-09-09: the reader waited for one, so a turn that stopped on a
    clarification settled as a SUCCESS with the tokens streamed before it."""

    async def _run(self, chunks: list[SimpleNamespace]) -> Any:
        service = _service_yielding(chunks)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            return await stream_instruction(_request())

    async def test_a_draft_critique_is_captured_whole(self) -> None:
        content = {"tool_name": "mcp_x_delete", "tool_args": {"target": "the archive"}}
        result = await self._run(
            _asked(
                draft_id="draft_1",
                draft_type="tool_call",
                draft_content=content,
                tool_name="mcp_x_delete",
                registry_ids=["draft_1"],
                step_id=None,
            )
        )

        assert result.outcome is RunOutcome.WAITING
        assert result.interrupt is not None
        assert result.interrupt.kind == "draft_critique"
        assert result.interrupt.question == "Je supprime « the archive » ?"
        assert result.interrupt.draft == {
            "draft_id": "draft_1",
            "draft_type": "tool_call",
            "draft_content": content,
            "tool_name": "mcp_x_delete",
        }

    async def test_a_batch_is_captured_whole(self) -> None:
        """Approving the first of three must never run the other two unseen:
        every draft of the batch travels with the interrupt."""
        first = {"to": "a@example.org", "body": "one"}
        second = {"to": "b@example.org", "body": "two"}
        result = await self._run(
            _asked(
                draft_id="draft_1",
                draft_type="email",
                draft_content=first,
                tool_name="send_email_tool",
                batch_total=2,
                batch_drafts=[
                    {"draft_id": "draft_1", "draft_type": "email", "draft_content": first},
                    {"draft_id": "draft_2", "draft_type": "email", "draft_content": second},
                ],
            )
        )
        assert result.interrupt is not None
        assert result.interrupt.draft is not None
        assert result.interrupt.draft["batch"] == [
            {"draft_id": "draft_1", "draft_type": "email", "draft_content": first},
            {"draft_id": "draft_2", "draft_type": "email", "draft_content": second},
        ]

    async def test_a_lone_draft_carries_no_batch(self) -> None:
        result = await self._run(
            _asked(draft_id="d", draft_type="email", draft_content={}, tool_name="t")
        )
        assert result.interrupt is not None
        assert result.interrupt.draft is not None
        assert "batch" not in result.interrupt.draft

    async def test_the_generated_question_wins_over_its_tokens(self) -> None:
        """The completion chunk carries the question the chat archives; the
        tokens are its streaming, possibly of a word-split fallback."""
        result = await self._run(_asked(kind="clarification"))
        assert result.interrupt is not None
        assert result.interrupt.question == "Je supprime « the archive » ?"

    async def test_the_tokens_are_the_question_when_nothing_else_names_it(self) -> None:
        chunks = _asked(kind="clarification")
        chunks[-1] = _chunk("hitl_interrupt_complete", "", {"message_id": "m-1"})
        result = await self._run(chunks)
        assert result.interrupt is not None
        assert result.interrupt.question == "Je supprime ?"

    async def test_any_other_question_carries_no_draft(self) -> None:
        result = await self._run(_asked(kind="clarification", question="Quel jour ?"))
        assert result.interrupt is not None
        assert result.interrupt.kind == "clarification"
        assert result.interrupt.draft is None
        assert result.interrupt.drafts == ()

    async def test_every_draft_the_question_asks_is_captured(self) -> None:
        """A device asking for concise answers is told which acts wait (external access)."""
        first = {"to": "a@example.org"}
        sequence = [
            {"draft_type": "email", "draft_content": first},
            {"draft_type": "sms", "draft_content": {"body": "J'arrive"}},
        ]

        result = await self._run(
            _asked(
                draft_id="d",
                draft_type="email",
                draft_content=first,
                tool_name="t",
                sequence_index=1,
                sequence_total=2,
                sequence_drafts=sequence,
            )
        )

        assert result.interrupt is not None
        assert result.interrupt.drafts == (
            AskedDraft("email", first),
            AskedDraft("sms", {"body": "J'arrive"}),
        )
        assert "sequence" not in (result.interrupt.draft or {}), "a ticket's draft is unchanged"

    async def test_the_metadata_alone_is_already_a_stop(self) -> None:
        """A stream that broke while generating the question still left the
        graph paused on it: the turn did not finish."""
        result = await self._run(_asked(kind="clarification")[:1])
        assert result.outcome is RunOutcome.WAITING
        assert result.interrupt is not None
        assert result.interrupt.question == ""

    async def test_what_was_streamed_before_the_question_is_kept(self) -> None:
        result = await self._run([_chunk("token", "Trouvé. "), *_asked(kind="clarification")])
        assert result.text == "Trouvé. "

    async def test_a_turn_that_never_asked_is_not_a_stop(self) -> None:
        result = await self._run([_chunk("token", "Done.")])
        assert result.outcome is RunOutcome.SUCCESS
        assert result.interrupt is None

    async def test_the_generator_is_consumed_to_its_end(self) -> None:
        """Its tail commits the token accounting; breaking out would skip it."""
        tail_reached = False

        async def stream(**_: Any) -> Any:
            nonlocal tail_reached
            for chunk in _asked(kind="clarification"):
                yield chunk
            tail_reached = True

        service = MagicMock()
        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())
        assert tail_reached is True

    async def test_a_transient_failure_is_retried_with_a_fresh_session(self) -> None:
        """Attempt 1 may have half-run the graph; attempt 2 must not resume a
        broken checkpoint."""
        service = MagicMock()
        attempts: list[dict[str, Any]] = []

        def stream(**kwargs: Any) -> Any:
            attempts.append(kwargs)

            async def generator() -> Any:
                if len(attempts) == 1:
                    raise ConnectionError("provider blinked")
                yield _chunk("token", "second time lucky")

            return generator()

        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.SUCCESS
        assert result.attempts == 2
        assert attempts[0]["session_id"] != attempts[1]["session_id"]

    async def test_every_attempt_asks_the_idempotent_archive_door_for_the_request(self) -> None:
        """A first attempt can fail before archiving; SQL proves once-only insertion."""
        service = MagicMock()
        attempts: list[dict[str, Any]] = []

        def stream(**kwargs: Any) -> Any:
            attempts.append(kwargs)

            async def generator() -> Any:
                if len(attempts) == 1:
                    raise ConnectionError("provider blinked")
                yield _chunk("token", "ok")

            return generator()

        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())
        assert attempts[0]["archive_user_message"] is True
        assert attempts[1]["archive_user_message"] is True

    async def test_exhausting_the_attempts_settles_as_failed(self) -> None:
        service = MagicMock()

        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                raise ConnectionError("provider down")
                yield  # pragma: no cover - unreachable, makes it a generator

            return generator()

        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request(max_attempts=2))
        assert result.outcome is RunOutcome.FAILED
        assert result.attempts == 2
        assert result.error and "ConnectionError" in result.error
        assert result.error_code == "ConnectionError"

    async def test_a_non_transient_failure_is_not_retried(self) -> None:
        service = MagicMock()
        calls: list[int] = []

        def stream(**_kwargs: Any) -> Any:
            calls.append(1)

            async def generator() -> Any:
                raise ValueError("a bug, not a blip")
                yield  # pragma: no cover

            return generator()

        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request(max_attempts=3))
        assert result.outcome is RunOutcome.FAILED
        assert len(calls) == 1
        assert result.error_code == "ValueError"

    async def test_a_timeout_settles_as_failed_and_names_the_bound(self) -> None:
        service = MagicMock()

        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                await asyncio.sleep(5)
                yield _chunk("token", "too late")

            return generator()

        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request(timeout_seconds=0, max_attempts=1))
        assert result.outcome is RunOutcome.FAILED
        assert result.error and "timed out" in result.error
        assert result.error_code == "TimeoutError"


class TestTheOriginTravelsWithTheTurn:
    async def test_the_run_publishes_its_origin_to_the_turn(self) -> None:
        """The archive enrichers and the gate both read it from there."""
        seen: list[str | None] = []

        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                origin = current_origin()
                seen.append(origin.ticket_id if origin else None)
                yield _chunk("token", "ok")

            return generator()

        service = MagicMock()
        service.stream_chat_response = MagicMock(side_effect=stream)
        origin = RunOrigin(kind="workboard", ticket_id="t-1", run_id="r-1")
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request(origin=origin))
        assert seen == ["t-1"]
        assert result.refusals == []

    async def test_the_origin_is_cleared_afterwards(self) -> None:
        """A leaked ContextVar would hide the NEXT chat turn from its reader."""
        service = _service_yielding([_chunk("token", "ok")])
        origin = RunOrigin(kind="workboard", ticket_id="t-1", run_id="r-1")
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request(origin=origin))
        assert current_origin() is None

    async def test_a_refusal_collected_during_the_turn_reaches_the_result(self) -> None:
        """This is what lets the settle read a CODE instead of the prose."""
        from src.domains.agents.api.run_origin import record_refusal

        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                record_refusal("send_email_tool", "confirmation_impossible_unattended")
                yield _chunk("token", "I could not send it.")

            return generator()

        service = MagicMock()
        service.stream_chat_response = MagicMock(side_effect=stream)
        origin = RunOrigin(kind="workboard", ticket_id="t-1", run_id="r-1")
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request(origin=origin))
        assert result.refusals == [("send_email_tool", "confirmation_impossible_unattended")]
        assert result.outcome is RunOutcome.WAITING, "a refusal means it needs the person"

    async def test_without_an_origin_nothing_is_published(self) -> None:
        """The routine path keeps its behaviour: no origin, no stamp."""
        seen: list[Any] = []

        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                seen.append(current_origin())
                yield _chunk("token", "ok")

            return generator()

        service = MagicMock()
        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())
        assert seen == [None]


class TestWhetherAPersonWaitsIsDeclaredForTheWholeRun:
    """A routine, a ticket or a relay feeds no chat latency (2026-10-18:
    morning routines made ``SSELatencyP95High`` fire every day for a month)."""

    @staticmethod
    def _service_recording(seen: list[bool]) -> MagicMock:
        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                seen.append(a_person_is_waiting())
                yield _chunk("token", "ok")

            return generator()

        service = MagicMock()
        service.stream_chat_response = MagicMock(side_effect=stream)
        return service

    async def test_a_run_nobody_waits_for_is_declared_unattended(self) -> None:
        seen: list[bool] = []
        with patch(
            "src.domains.agents.api.service.AgentService",
            return_value=self._service_recording(seen),
        ):
            await stream_instruction(_request())
        assert seen == [False]
        assert a_person_is_waiting() is True, "the declaration must not outlive the run"

    async def test_a_person_on_the_line_is_waiting(self) -> None:
        seen: list[bool] = []
        with patch(
            "src.domains.agents.api.service.AgentService",
            return_value=self._service_recording(seen),
        ):
            await stream_instruction(_request(person_waiting=True))
        assert seen == [True]


class TestTheStreamsOwnRefusalIsRead:
    """An error chunk is a VERDICT, not silence.

    Measured 2026-09-10: the reader knew four chunk types and dropped every
    other, so a stream that refused — a spend ceiling, a provider failure, a
    question already pending on the conversation — left it with no token and
    no interrupt. The run then settled SUCCESS with an empty answer, which
    `plan_settle` reads as `workboard_empty_answer`: the ticket told the
    person LIA had nothing to say, burnt one of its ten runs, and scheduled
    no retry. An invented diagnosis (ADR-182) on the one line they read.

    The code is read from the chunk's METADATA, never from its sentence: that
    sentence is localized by the frontend and would change under us.
    """

    async def test_a_spend_ceiling_settles_as_quota_blocked(self) -> None:
        service = _service_yielding(
            [
                _chunk(
                    "error",
                    "Daily budget exhausted",
                    {"error_code": "instance_budget_exhausted", "limit": "instance_daily_budget"},
                )
            ]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.QUOTA_BLOCKED
        assert result.outcome is not RunOutcome.SUCCESS
        assert result.error_code == "instance_budget_exhausted"

    async def test_a_per_account_ceiling_is_the_same_verdict(self) -> None:
        service = _service_yielding(
            [_chunk("error", "Limit reached", {"error_code": "usage_limit_exceeded"})]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.QUOTA_BLOCKED

    async def test_a_refusal_is_never_retried(self) -> None:
        """A ceiling that refused this call refuses the next one too."""
        service = _service_yielding(
            [_chunk("error", "Limit reached", {"error_code": "usage_limit_exceeded"})]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.attempts == 1
        assert len(service.calls) == 1

    async def test_any_other_error_settles_as_a_failure_carrying_its_message(self) -> None:
        service = _service_yielding([_chunk("error", "provider unavailable", {})])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.FAILED
        assert result.error is not None
        assert "provider unavailable" in result.error

    async def test_an_error_with_no_metadata_is_still_a_failure(self) -> None:
        """A chunk that carries no mapping must not crash the reader."""
        service = _service_yielding([_chunk("error", "boom")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.FAILED

    async def test_a_refusal_no_longer_reads_as_an_empty_answer(self) -> None:
        """The defect itself, stated as the property that closes it."""
        service = _service_yielding(
            [_chunk("error", "Limit reached", {"error_code": "usage_limit_exceeded"})]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert not (result.outcome is RunOutcome.SUCCESS and result.text == "")

    async def test_tokens_streamed_before_the_refusal_are_kept(self) -> None:
        """Whatever was said still travels — the verdict decides, not the text."""
        service = _service_yielding(
            [
                _chunk("token", "Je regarde"),
                _chunk("error", "Limit reached", {"error_code": "usage_limit_exceeded"}),
            ]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.QUOTA_BLOCKED
        assert result.text == "Je regarde"

    async def test_a_question_already_asked_still_wins(self) -> None:
        """A turn that delivered its question stopped ON the question."""
        service = _service_yielding(
            [*_asked(kind="clarification"), _chunk("error", "late", {"error_code": "whatever"})]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.outcome is RunOutcome.WAITING


class TestATurnSpokenByThePerson:
    """An owner call's relay is the person's OWN turn (phone-as-a-channel, lot 4).

    Unattended runs are automated and pre-approved by construction; a relay is
    the opposite on every flag: the six extractions run, a plan is not
    auto-approved, the person's own execution mode and preferences apply.
    """

    async def test_it_is_not_automated_and_carries_the_persons_preferences(self) -> None:
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(
                _request(
                    spoken_by_person=True,
                    execution_mode="react",
                    memory_enabled=True,
                    journals_enabled=True,
                    psyche_enabled=False,
                )
            )
        kwargs = service.calls[0]
        assert kwargs["is_automated_source"] is False
        assert kwargs["auto_approve_plan"] is False
        assert kwargs["user_execution_mode"] == "react"
        assert kwargs["user_memory_enabled"] is True
        assert kwargs["user_journals_enabled"] is True
        assert kwargs["user_psyche_enabled"] is False

    async def test_an_unattended_run_is_untouched(self) -> None:
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())
        kwargs = service.calls[0]
        assert kwargs["is_automated_source"] is True
        assert kwargs["auto_approve_plan"] is True
        assert kwargs.get("user_memory_enabled", False) is False

    async def test_the_context_carries_the_flags_and_the_mode(self) -> None:
        user = SimpleNamespace(
            is_active=True,
            language="fr",
            timezone="Europe/Paris",
            full_name="Alice Martin",
            email="alice@example.test",
            response_display_mode="cards",
            execution_mode="react",
            memory_enabled=True,
            journals_enabled=False,
            psyche_enabled=True,
        )
        service = MagicMock()
        service.get_user_by_id = AsyncMock(return_value=user)
        with patch("src.domains.users.service.UserService", return_value=service):
            context = await resolve_run_context(MagicMock(), USER)
        assert context is not None
        assert context.execution_mode == "react"
        assert context.memory_enabled is True
        assert context.journals_enabled is False
        assert context.psyche_enabled is True


class TestADelegatedVoiceTurn:
    """A voice session's delegation is a chat turn the engine drives (ADR-301).

    Three things travel that no ticket needs: the session's KEY (the rows are
    stamped so the closing card finds them), the words the person actually
    spoke (archived beside the request), and — when LIA had asked a question —
    the run the answer resumes, whose id the turn REUSES for its accounting
    exactly as the chat router does.
    """

    async def test_the_session_stamp_and_the_spoken_words_reach_the_turn(self) -> None:
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(
                _request(live_session_id="phone_call_abc", spoken_text="Rappelle-moi la banque")
            )
        kwargs = service.calls[0]
        assert kwargs["live_session_id"] == "phone_call_abc"
        assert kwargs["spoken_text"] == "Rappelle-moi la banque"

    async def test_an_answer_to_a_pending_question_resumes_that_run(self) -> None:
        service = _service_yielding([_chunk("token", "ok")])
        with (
            patch("src.domains.agents.api.service.AgentService", return_value=service),
            patch(
                "src.domains.agents.api.hitl_pending.check_pending_hitl_uncached",
                AsyncMock(
                    return_value={
                        "run_id": "run-asked",
                        "action_requests": [{"type": "clarification"}],
                    }
                ),
            ),
        ):
            await stream_instruction(_request(resume_pending=True))
        kwargs = service.calls[0]
        assert kwargs["original_run_id"] == "run-asked"
        assert kwargs["run_id"] == "run-asked"

    async def test_an_unattended_run_resumes_nothing(self) -> None:
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())
        kwargs = service.calls[0]
        assert kwargs["original_run_id"] is None
        assert kwargs["live_session_id"] is None
        assert kwargs["spoken_text"] is None

    async def test_the_register_of_the_answer_is_read_from_the_done_chunk(self) -> None:
        """The delivery note the voice restitutes (ADR-253) rides ``done``."""
        service = _service_yielding(
            [
                _chunk("token", "Bonjour"),
                _chunk("done", "", {"expressivity": {"register": "warm", "face": "smile"}}),
            ]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.register == "warm"

    async def test_a_turn_with_no_annotation_carries_no_register(self) -> None:
        service = _service_yielding([_chunk("token", "ok"), _chunk("done", "", {})])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request())
        assert result.register is None


@pytest.mark.unit
class TestTheRunSpeaksItsPersonsLanguage:
    """A routine or a ticket has no request: whatever the run writes without an
    explicit language speaks the person's (ADR-323)."""

    async def test_the_attempts_run_under_the_request_language_then_restore(self) -> None:
        person = next(code for code in ("it", "es") if code != settings.default_language)
        heard: list[str] = []

        async def _attempts(_request: StreamRequest) -> MagicMock:
            heard.append(resolve_language())
            return MagicMock()

        with patch(
            "src.infrastructure.scheduler.out_of_turn_run._attempt_until_settled",
            new=_attempts,
        ):
            await stream_instruction(_request(language=person))

        assert heard == [person]
        assert resolve_language() == settings.default_language


class TestTakingBackTheQuestionOfARun:
    """N10's safety net: the routine settles AFTER it, so it must never raise."""

    async def test_a_thread_nobody_could_name_clears_nothing(self) -> None:
        with patch("src.domains.agents.utils.hitl_store.HITLStore") as store:
            assert await clear_question_of_run(None) is False
        store.assert_not_called()

    async def test_a_store_that_fails_answers_false_and_never_raises(
        self, runtime: RunAdmission
    ) -> None:
        failing = MagicMock(clear_interrupt_for_run=AsyncMock(side_effect=ConnectionError("down")))
        with (
            patch("src.domains.agents.utils.hitl_store.HITLStore", return_value=failing),
            patch(
                "src.infrastructure.cache.redis.get_redis_cache",
                AsyncMock(return_value=MagicMock()),
            ),
        ):
            assert await clear_question_of_run(runtime) is False
        failing.clear_interrupt_for_run.assert_awaited_once()


def _blinking_then(answer: str) -> tuple[MagicMock, list[int]]:
    """A service whose first attempt blinks (a transient error), then answers."""
    attempts: list[int] = []

    def stream(**_kwargs: Any) -> Any:
        attempts.append(1)

        async def generator() -> Any:
            if len(attempts) == 1:
                raise ConnectionError("provider blinked")
            yield _chunk("token", answer)

        return generator()

    service = MagicMock()
    service.stream_chat_response = MagicMock(side_effect=stream)
    return service, attempts


class TestARetryNeverReplaysAnAction:
    """Point 20, observed in production: a routine's attempt reached its bound
    while a browser task ran, and the retry did the browser tasks again. A
    retry replays the WHOLE turn, so it is refused as soon as the run's register
    shows that an attempt may have acted (ADR-263: absence of an exception is no
    proof that nothing happened)."""

    async def test_a_blink_after_an_action_is_not_retried(self) -> None:
        service, attempts = _blinking_then("second time")
        with (
            patch("src.domains.agents.api.service.AgentService", return_value=service),
            patch(f"{_ENGINE}._run_acted", AsyncMock(return_value=True)) as acted,
        ):
            result = await stream_instruction(_request(run_id="run-1", max_attempts=2))

        assert len(attempts) == 1
        acted.assert_awaited_once_with("run-1")
        assert result.outcome is RunOutcome.FAILED
        assert result.error and "ConnectionError" in result.error

    async def test_a_blink_before_any_action_is_retried(self) -> None:
        service, attempts = _blinking_then("second time")
        with (
            patch("src.domains.agents.api.service.AgentService", return_value=service),
            patch(f"{_ENGINE}._run_acted", AsyncMock(return_value=False)),
        ):
            result = await stream_instruction(_request(run_id="run-1", max_attempts=2))

        assert len(attempts) == 2
        assert result.outcome is RunOutcome.SUCCESS

    async def test_the_last_attempt_reads_nothing(self) -> None:
        """No retry is left to refuse: the register is not even read."""
        service, _attempts = _blinking_then("unused")
        with (
            patch("src.domains.agents.api.service.AgentService", return_value=service),
            patch(f"{_ENGINE}._run_acted", AsyncMock(return_value=False)) as acted,
        ):
            result = await stream_instruction(_request(run_id="run-1", max_attempts=1))

        acted.assert_not_awaited()
        assert result.outcome is RunOutcome.FAILED

    async def test_a_register_it_cannot_read_never_retries(self) -> None:
        """Doubt never retries: an action that may have happened must not happen twice."""

        def _down() -> Any:
            raise ConnectionError("database down")

        with patch("src.infrastructure.database.session.get_db_context", _down):
            assert await _run_acted("run-1") is True

    async def test_a_run_without_an_id_has_nothing_to_read(self) -> None:
        """A caller that names no run keeps the retry it always had."""
        with patch("src.infrastructure.database.session.get_db_context") as opened:
            assert await _run_acted(None) is False
        opened.assert_not_called()


class TestARoutinePreapprovalTravelsWithTheTurn:
    """Spec D9: the routine's ticked servers reach the gate through the stream."""

    async def test_the_run_publishes_its_preapproval_then_clears_it(self) -> None:
        from src.domains.shared.mcp_preapproval import MCPPreapproval, current_mcp_preapproval

        seen: list[MCPPreapproval | None] = []

        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                seen.append(current_mcp_preapproval())
                yield _chunk("token", "ok")

            return generator()

        service = MagicMock()
        service.stream_chat_response = MagicMock(side_effect=stream)
        preapproval = MCPPreapproval(servers=frozenset({"notes"}), routine_id="r-9")
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request(mcp_preapproval=preapproval))

        assert seen == [preapproval]
        assert current_mcp_preapproval() is None, "a leak would pre-approve the next turn"


@pytest.mark.unit
class TestARoutineToldToNotifyOnlyOfSomethingNew:
    """The routine's option reaches the answering model through the stream, and
    the model's declaration comes back on ``done`` (ADR-265 amendment 2026-11-12 c)."""

    async def test_the_run_publishes_the_option_then_clears_it(self) -> None:
        from src.domains.agents.services.nothing_new import is_quiet_run

        seen: list[bool] = []

        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                seen.append(is_quiet_run())
                yield _chunk("token", "ok")

            return generator()

        service = MagicMock()
        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request(quiet_when_nothing_new=True))

        assert seen == [True]
        assert is_quiet_run() is False, "a leak would teach the next turn the tag"

    async def test_a_run_that_tells_everything_publishes_nothing(self) -> None:
        from src.domains.agents.services.nothing_new import is_quiet_run

        seen: list[bool] = []

        def stream(**_kwargs: Any) -> Any:
            async def generator() -> Any:
                seen.append(is_quiet_run())
                yield _chunk("token", "ok")

            return generator()

        service = MagicMock()
        service.stream_chat_response = MagicMock(side_effect=stream)
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            await stream_instruction(_request())

        assert seen == [False]

    async def test_the_declaration_is_read_from_the_done_chunk(self) -> None:
        service = _service_yielding(
            [_chunk("token", "Nothing new."), _chunk("done", "", {"nothing_new": True})]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request(quiet_when_nothing_new=True))

        assert (result.outcome, result.nothing_new) == (RunOutcome.SUCCESS, True)

    @pytest.mark.parametrize("metadata", [{}, {"nothing_new": False}, {"nothing_new": "yes"}])
    async def test_anything_but_an_explicit_declaration_tells_the_owner(
        self, metadata: dict[str, Any]
    ) -> None:
        service = _service_yielding(
            [_chunk("token", "Two invoices."), _chunk("done", "", metadata)]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request(quiet_when_nothing_new=True))

        assert result.nothing_new is False

    async def test_a_turn_with_no_done_chunk_declares_nothing(self) -> None:
        service = _service_yielding([_chunk("token", "ok")])
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            result = await stream_instruction(_request(quiet_when_nothing_new=True))

        assert result.nothing_new is False


class TestAnAnswerNobodyWroteIsAFailure:
    """ADR-303 amendment 2026-11-24: the response node says why in place of an
    answer the model did not write — a refusal, an empty reply, its own timeout
    or error — and declares it on the ``done`` chunk. With nobody watching, a run
    that ends on that apology failed: six routines « succeeded » on 2026-11-24
    with nothing in the chat."""

    async def _run(self, done_metadata: dict[str, Any]) -> Any:
        service = _service_yielding(
            [
                _chunk("token", "Je n'ai pas pu rédiger cette réponse."),
                _chunk("done", "", done_metadata),
            ]
        )
        with patch("src.domains.agents.api.service.AgentService", return_value=service):
            return await stream_instruction(_request()), service

    async def test_the_declaration_settles_the_run_as_failed(self) -> None:
        from src.domains.agents.services.unanswered import DONE_KEY, FAILURE_CODE

        result, _ = await self._run({DONE_KEY: "reasoning_extraction"})

        assert result.outcome is RunOutcome.FAILED
        assert result.error_code == FAILURE_CODE
        assert result.error is not None and "reasoning_extraction" in result.error

    async def test_the_apology_stays_the_text_a_caller_may_show(self) -> None:
        from src.domains.agents.services.unanswered import DONE_KEY

        result, _ = await self._run({DONE_KEY: "empty"})

        assert result.text == "Je n'ai pas pu rédiger cette réponse."

    async def test_it_is_never_retried(self) -> None:
        """The turn ran its tools: replaying it would replay them."""
        from src.domains.agents.services.unanswered import DONE_KEY

        result, service = await self._run({DONE_KEY: "timeout"})

        assert result.attempts == 1 and len(service.calls) == 1

    async def test_a_done_chunk_without_it_is_a_success(self) -> None:
        result, _ = await self._run({})

        assert result.outcome is RunOutcome.SUCCESS
