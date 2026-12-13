"""A device's message, end to end on PostgreSQL and Redis: the real admission, a stubbed graph.

Only the graph's body is substituted (``AgentService._stream_with_new_services``) and the session
composition; the admission, the execution's close, the question store, the stop signal, the
idempotency key and the facts the observation reads are production code.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.access_levels import AccessLevel
from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.run_authority import current_run_authority
from src.domains.agents.api import internal_admission, stream_gates
from src.domains.agents.api.access_scope import current_external_access
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface
from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.agents.api.service import AgentService
from src.domains.agents.utils import HITLStore
from src.domains.conversations.models import ConversationMessage
from src.domains.external_access import discussions, errors, observation, turns
from src.domains.external_access.discussions import resolve_discussion
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.turns import ExternalTurnService, SubmitCommand
from src.domains.external_access.views import TurnStatus, TurnView
from src.domains.external_access.vocabulary import CredentialKind
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult, UsageLimitService
from src.domains.users.models import User
from src.infrastructure.streaming import run_admission, runtime_redis

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


#: The graph body's positional parameters, in ``AgentService._stream_with_new_services``'s order.
_POSITIONAL = (
    "user_message",
    "user_id",
    "session_id",
    "user_timezone",
    "user_language",
    "user_display_name",
    "original_run_id",
    "browser_context",
    "user_memory_enabled",
    "user_journals_enabled",
    "user_psyche_enabled",
    "user_display_mode",
    "user_execution_mode",
    "is_automated_source",
    "auto_approve_plan",
    "attachment_ids",
)


@dataclass
class _Graph:
    """The stubbed graph body: what it was called with, and whether it waits."""

    engine: AsyncEngine
    calls: list[dict[str, Any]] = field(default_factory=list)
    answer: str = "Il fera 12 °C demain."
    gate: asyncio.Event | None = None
    started: asyncio.Event = field(default_factory=asyncio.Event)

    async def body(self, *args: Any, **kwargs: Any) -> AsyncGenerator[ChatStreamChunk]:
        authority = current_run_authority()
        assert authority is not None
        named = dict(zip(_POSITIONAL, args, strict=False))
        self.calls.append(
            {**named, **kwargs, "surface": answer_surface(), "access": current_external_access()}
        )
        self.started.set()
        if self.gate is not None:
            await self.gate.wait()
        # The real body archives the answer: written here as it writes it.
        async with AsyncSession(self.engine) as db:
            db.add(
                ConversationMessage(
                    conversation_id=authority.admission.target.id,
                    role="assistant",
                    content=self.answer,
                    message_metadata={"run_id": authority.admission.run_id},
                )
            )
            await db.commit()
        yield ChatStreamChunk(type="token", content=self.answer)
        yield ChatStreamChunk(type="done", content="")


@pytest_asyncio.fixture
async def graph(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[_Graph]:
    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    for module in (
        internal_admission,
        run_admission,
        runtime_redis,
        discussions,
        observation,
        turns,
    ):
        monkeypatch.setattr(module, "get_db_context", session)

    async def no_refusal(owner: object) -> None:
        return None

    async def allowed(_: object) -> UsageLimitCheckResult:
        return UsageLimitCheckResult(True, UsageLimitStatus.OK, None, None)

    stub = _Graph(engine=async_engine)
    monkeypatch.setattr(stream_gates, "usage_limit_error_chunk", no_refusal)
    monkeypatch.setattr(stream_gates, "capture_location_fire_and_forget", lambda *_: None)
    monkeypatch.setattr(AgentService, "_stream_with_new_services", stub.body)
    monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(allowed))
    monkeypatch.setattr(settings, "background_runs_cancel_poll_seconds", 0.05)
    monkeypatch.setattr(settings, "external_access_poll_interval_seconds", 1)
    yield stub


async def _principal(engine: AsyncEngine, identities: list[UUID]) -> ExternalPrincipal:
    # The run context validates the account's address: a reserved domain (.test) is refused.
    owner = uuid4()
    async with AsyncSession(engine) as db:
        db.add(
            User(
                id=owner,
                email=f"external-{owner.hex[:12]}@example.com",
                full_name="Fictional device owner",
                is_active=True,
                is_verified=True,
                timezone="UTC",
                language="fr",
            )
        )
        await db.flush()
        identities.append(owner)
        await db.commit()
    return ExternalPrincipal(
        user_id=owner,
        grant_id=uuid4(),
        kind=CredentialKind.PERSONAL_KEY,
        level=AccessLevel.STANDARD,
        concise_answers=True,
        language="fr",
        timezone="UTC",
    )


async def _settled(
    service: ExternalTurnService, principal: ExternalPrincipal, view: TurnView
) -> TurnView:
    assert view.request is not None
    for _ in range(40):
        observed = await service.observe(principal, view.request, wait_seconds=0)
        if observed.status is not TurnStatus.RUNNING:
            return observed
        await asyncio.sleep(0.25)
    raise AssertionError("the turn never settled")


async def _seed_question(
    principal: ExternalPrincipal, kind: str, run_id: str, **request: object
) -> None:
    """A question LIA left in Main, as a turn that stopped on it leaves it."""
    main = await resolve_discussion(
        principal.user_id, None, create_if_missing=False, request_id=uuid4()
    )
    async with run_admission.execution_for_turn(
        principal.user_id, target=main.ref, admission=None, run_id=run_id, language="fr"
    ):
        store = HITLStore(redis_client=await run_admission.get_redis_cache(), ttl_seconds=120)
        await store.save_interrupt(
            str(main.ref.runtime_id),
            {"run_id": run_id, "action_requests": [{"type": kind, **request}]},
        )


async def test_a_message_is_answered_as_the_persons_own_turn(
    graph: _Graph, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    principal = await _principal(async_engine, committed_user_ids)

    view = await ExternalTurnService().submit(
        principal, SubmitCommand(text="Quelle météo demain ?")
    )

    assert (view.status, view.text) == (TurnStatus.ANSWERED, "Il fera 12 °C demain.")
    assert view.request is not None and view.discussion.kind.value == "main"
    call = graph.calls[0]
    assert call["surface"] is AnswerSurface.EXTERNAL
    assert call["access"].grant_id == principal.grant_id and call["access"].concise is True
    assert call["is_automated_source"] is False and call["user_display_mode"] == "markdown"


async def test_a_wait_that_elapses_hands_a_handle_and_the_turn_goes_on(
    graph: _Graph, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    principal = await _principal(async_engine, committed_user_ids)
    graph.gate = asyncio.Event()
    service = ExternalTurnService()

    view = await service.submit(principal, SubmitCommand(text="Résume mes mails", wait_seconds=0))
    assert view.status is TurnStatus.RUNNING and view.request is not None
    graph.gate.set()
    settled = await _settled(service, principal, view)

    assert (settled.status, settled.text) == (TurnStatus.ANSWERED, "Il fera 12 °C demain.")


async def test_a_confirmation_pending_is_never_answered_from_a_device(
    graph: _Graph, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    principal = await _principal(async_engine, committed_user_ids)
    await _seed_question(principal, "draft_critique", "draft-run")

    view = await ExternalTurnService().submit(principal, SubmitCommand(text="oui"))

    assert view.status is TurnStatus.QUESTION_PENDING and view.confirm_url
    assert view.request is None and graph.calls == []


async def test_a_concise_key_hears_which_act_waits_and_not_its_card(
    graph: _Graph, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    principal = await _principal(async_engine, committed_user_ids)
    await _seed_question(
        principal,
        "draft_critique",
        "draft-run",
        draft_type="email",
        draft_content={"to": "paul@example.org", "subject": "Point", "body": "Bonjour Paul"},
    )

    view = await ExternalTurnService().submit(principal, SubmitCommand(text="oui"))

    assert view.status is TurnStatus.QUESTION_PENDING and graph.calls == []
    assert view.text == "À confirmer dans LIA : Email à paul@example.org"
    assert view.confirm_url is not None and view.confirm_url not in view.text


async def test_the_next_message_answers_a_clarification(
    graph: _Graph, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    principal = await _principal(async_engine, committed_user_ids)
    await _seed_question(principal, "clarification", "question-run")

    view = await ExternalTurnService().submit(principal, SubmitCommand(text="Paul Martin"))

    assert view.status is TurnStatus.ANSWERED
    assert graph.calls[0]["original_run_id"] == "question-run"


async def test_an_idempotent_retry_observes_the_first_turn(
    graph: _Graph, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    principal = await _principal(async_engine, committed_user_ids)
    graph.gate = asyncio.Event()
    service = ExternalTurnService()
    command = SubmitCommand(text="Allume le salon", wait_seconds=0, idempotency_key="k-1")

    first = await service.submit(principal, command)
    second = await service.submit(principal, command)
    graph.gate.set()
    await _settled(service, principal, first)

    assert first.request == second.request and len(graph.calls) == 1
    with pytest.raises(BaseAPIException) as reused:
        await service.submit(principal, replace(command, text="Éteins le salon"))
    detail = reused.value.detail
    assert isinstance(detail, dict) and detail["code"] == errors.IDEMPOTENCY_KEY_REUSED


async def test_a_stop_from_the_device_ends_the_turn_interrupted(
    graph: _Graph, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    principal = await _principal(async_engine, committed_user_ids)
    graph.gate = asyncio.Event()
    service = ExternalTurnService()

    view = await service.submit(principal, SubmitCommand(text="Cherche longtemps", wait_seconds=0))
    await asyncio.wait_for(graph.started.wait(), timeout=10)
    await service.cancel(principal, view.request or "")
    settled = await _settled(service, principal, view)

    assert (settled.status, settled.error_code) == (TurnStatus.FAILED, "interrupted")


async def test_a_discussion_reset_on_the_way_is_said(
    graph: _Graph,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    principal = await _principal(async_engine, committed_user_ids)
    resolved = await resolve_discussion(
        principal.user_id, None, create_if_missing=False, request_id=uuid4()
    )
    stale = replace(resolved, ref=replace(resolved.ref, revision=resolved.ref.revision + 1))

    async def resolve_stale(*_: object, **__: object) -> object:
        return stale

    monkeypatch.setattr(turns, "resolve_discussion", resolve_stale)
    with pytest.raises(BaseAPIException) as refused:
        await ExternalTurnService().submit(principal, SubmitCommand(text="Bonjour"))

    detail = refused.value.detail
    assert isinstance(detail, dict)
    assert (refused.value.status_code, detail["code"]) == (
        status.HTTP_409_CONFLICT,
        errors.DISCUSSION_CHANGED,
    )
    assert graph.calls == []


async def test_a_device_that_cannot_read_headers_asks_for_its_latest_request(
    graph: _Graph, async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    principal = await _principal(async_engine, committed_user_ids)
    graph.gate = asyncio.Event()
    service = ExternalTurnService()

    view = await service.submit(principal, SubmitCommand(text="Résume ma journée", wait_seconds=0))
    running = await service.observe_latest(principal, wait_seconds=0)
    graph.gate.set()
    for _ in range(40):
        latest = await service.observe_latest(principal, wait_seconds=0)
        if latest.status is not TurnStatus.RUNNING:
            break
        await asyncio.sleep(0.25)

    assert running.status is TurnStatus.RUNNING and running.request == view.request
    assert latest.status is TurnStatus.ANSWERED and latest.text == "Il fera 12 °C demain."
    with pytest.raises(BaseAPIException) as unknown:
        await service.observe_latest(replace(principal, grant_id=uuid4()), wait_seconds=0)
    detail = unknown.value.detail
    assert isinstance(detail, dict) and detail["code"] == errors.REQUEST_UNKNOWN
