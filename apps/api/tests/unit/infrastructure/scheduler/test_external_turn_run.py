"""A device's message runs as the person's own turn: one attempt, stoppable, on a plain surface."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from src.core.access_levels import AccessLevel
from src.core.config import settings
from src.core.conversation_target import ConversationKind, ConversationRef
from src.domains.agents.api.access_scope import current_external_access
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface
from src.domains.agents.api.schemas import BrowserContext, BrowserGeolocation
from src.domains.external_access.discussions import ResolvedDiscussion
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.views import DiscussionView
from src.domains.external_access.vocabulary import CredentialKind
from src.infrastructure.scheduler import external_turn_run
from src.infrastructure.scheduler.external_turn_run import (
    ExternalTurnRequest,
    build_stream_request,
    run_external_turn,
)
from src.infrastructure.scheduler.out_of_turn_run import (
    RunContext,
    RunOutcome,
    RunResult,
    StreamRequest,
    unattended_turn_seconds,
)

pytestmark = pytest.mark.unit


def _request(**overrides: Any) -> ExternalTurnRequest:
    principal = ExternalPrincipal(
        user_id=uuid4(),
        grant_id=uuid4(),
        kind=CredentialKind.PERSONAL_KEY,
        level=AccessLevel.READ,
        concise_answers=True,
        language="fr",
        timezone="Europe/Paris",
    )
    discussion = uuid4()
    base: dict[str, Any] = {
        "principal": principal,
        "target": ResolvedDiscussion(
            ref=ConversationRef(principal.user_id, discussion, ConversationKind.MAIN, 4, uuid4()),
            view=DiscussionView(id=discussion, kind=ConversationKind.MAIN, title=None),
        ),
        "prompt": "Quelle météo demain ?",
        "run_id": "run-1",
        "original_run_id": None,
        "resume_pending": False,
        "browser_context": None,
        "execution_mode": "react",
        "context": RunContext(
            user=SimpleNamespace(),
            language="fr",
            timezone="Europe/Paris",
            display_name="Alice",
            display_mode="html_cards",
            execution_mode="pipeline",
            memory_enabled=True,
            journals_enabled=False,
            psyche_enabled=True,
        ),
        "admitted": asyncio.Event(),
    }
    base.update(overrides)
    return ExternalTurnRequest(**base)


def test_the_turn_is_the_persons_own_in_plain_text_once_and_stoppable() -> None:
    request = _request()
    stream = build_stream_request(request)

    assert stream.display_mode == "markdown" and stream.max_attempts == 1
    assert stream.cancellable is True and stream.spoken_by_person is True
    assert stream.person_waiting is True
    assert stream.execution_mode == "react"
    assert (stream.memory_enabled, stream.journals_enabled, stream.psyche_enabled) == (
        True,
        False,
        True,
    )
    assert stream.timeout_seconds == unattended_turn_seconds(
        settings.external_access_run_timeout_seconds
    )
    assert (stream.conversation_id, stream.conversation_revision) == (
        request.target.ref.id,
        4,
    )
    assert stream.session_id.startswith("external_")
    assert str(request.principal.grant_id) in stream.session_id


def test_an_answer_to_a_question_resumes_its_run_with_the_shared_position() -> None:
    position = BrowserContext(geolocation=BrowserGeolocation(lat=1.0, lon=2.0))
    stream = build_stream_request(
        _request(
            run_id="pending-run",
            original_run_id="pending-run",
            resume_pending=True,
            browser_context=position,
        )
    )

    assert stream.resume_pending is True
    assert stream.original_run_id == stream.run_id == "pending-run"
    assert stream.browser_context is position


@pytest.fixture
def driven(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    outcomes: list[RunOutcome] = []

    async def fake(request: StreamRequest, *, before_run: Any = None) -> RunResult:
        calls.append(
            {
                "surface": answer_surface(),
                "access": current_external_access(),
                "request": request,
            }
        )
        outcome = outcomes.pop(0) if outcomes else RunOutcome.SUCCESS
        if outcome is not RunOutcome.BUSY and before_run is not None:
            await before_run()
        return RunResult(outcome=outcome, text="ok")

    monkeypatch.setattr(external_turn_run, "stream_instruction", fake)
    monkeypatch.setattr(external_turn_run, "_BUSY_RETRY_SECONDS", 0.01)
    calls.append({"outcomes": outcomes})
    yield calls


async def test_the_contexts_say_the_surface_and_the_key_then_are_reset(
    driven: list[dict[str, Any]],
) -> None:
    request = _request()

    result = await run_external_turn(request)

    seen = driven[1]
    assert result.outcome is RunOutcome.SUCCESS and request.admitted.is_set()
    assert seen["surface"] is AnswerSurface.EXTERNAL
    assert seen["access"].grant_id == request.principal.grant_id
    assert (seen["access"].level, seen["access"].concise) == (AccessLevel.READ, True)
    assert answer_surface() is None and current_external_access() is None


async def test_what_admission_must_do_happens_before_the_device_is_told(
    driven: list[dict[str, Any]],
) -> None:
    order: list[str] = []
    admitted = asyncio.Event()

    async def bind() -> None:
        order.append("bound" if not admitted.is_set() else "late")

    await run_external_turn(_request(admitted=admitted, after_admission=bind))

    assert order == ["bound"] and admitted.is_set()


async def test_a_busy_account_is_asked_again_then_said_busy(
    driven: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    driven[0]["outcomes"].extend([RunOutcome.BUSY, RunOutcome.BUSY, RunOutcome.SUCCESS])

    result = await run_external_turn(_request())

    assert result.outcome is RunOutcome.SUCCESS and len(driven) == 4


async def test_a_busy_account_past_the_wait_is_busy(
    driven: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "external_access_admission_wait_seconds", 0)
    driven[0]["outcomes"].extend([RunOutcome.BUSY, RunOutcome.SUCCESS])
    request = _request()

    result = await run_external_turn(request)

    assert result.outcome is RunOutcome.BUSY and not request.admitted.is_set()
