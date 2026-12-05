"""Written rehearsal on real SQL and native ledgers, with only provider HTTP simulated."""

import asyncio
import json
from datetime import datetime
from uuid import UUID, uuid4

import httpx
import pytest
from langchain_openai import ChatOpenAI
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.requests import Request
from starlette.types import Message

from src.core.config import settings
from src.core.constants import TRAINING_CANCEL_POLL_SECONDS
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.agents.effects.models import AgentDecision
from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.models import TokenUsageLog
from src.domains.connectors import instance_search
from src.domains.connectors.clients.searxng_client import SearXNGClient
from src.domains.conversations.models import Conversation
from src.domains.training import invoke as model_door
from src.domains.training import runner
from src.domains.training.controls import TrainingControls
from src.domains.training.document_schemas import TrainingDocument
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.executions import Producer, TrainingExecutions
from src.domains.training.features import training_policy
from src.domains.training.history_window import omitted_note
from src.domains.training.run_reads import read_run
from src.domains.training.run_schemas import RunRequest
from src.domains.training.schemas import ControlCommand, CreateAttempt, Preparation, RevisionCommand
from src.domains.training.service import TrainingService
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from tests.helpers.committed_users import commit_owner
from tests.helpers.training_calls import WRAPPER, read_by

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def inert_native_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real configuration reader sees a key; all transport is still local inert HTTP."""
    monkeypatch.setenv("OPENAI_API_KEY", "inert-theatre-wire-key")


async def _prepare(engine: AsyncEngine, owner: UUID, *, research_during: bool = False) -> UUID:
    """Create and explicitly start a fictional exercise through native services."""
    async with AsyncSession(engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(
                    title="Fictional practice",
                    goal="Decline extra work",
                    research_during=research_during,
                    documents=[
                        TrainingDocument(
                            name="project-brief.txt", text="The delivery milestone is Friday."
                        )
                    ],
                ),
            ),
        )
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        return grant.resource_id


async def _reserve(
    engine: AsyncEngine, owner: UUID, identity: UUID, command: RunRequest
) -> Producer:
    async with AsyncSession(engine) as db:
        _, producer = await TrainingExecutions(db).reserve(owner, identity, command)
        assert producer is not None
        await db.commit()
        return producer


async def _serve(producer: Producer, purpose: str, window: int = 128_000) -> None:
    snapshot = get_llm_config_for_agent(
        settings, training_policy(producer.feature).slot_for(purpose)
    ).model_copy(deep=True)
    # The wire is an OpenAI-compatible fake: the snapshot names its provider and model,
    # whatever the slot's default (production's configuration since v6.2.0).
    snapshot.provider, snapshot.model, snapshot.context_window = "openai", "gpt-4.1-mini", window
    messages: asyncio.Queue[Message] = asyncio.Queue()
    request = Request({"type": "http", "method": "POST", "path": "/training"}, messages.get)
    await runner.serve(producer, purpose, "en", snapshot, request)


async def test_actor_then_separate_coach_use_native_billing_and_no_conversation(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await _prepare(async_engine, owner)
    requests: list[httpx.Request] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        system, envelope = (
            message["content"] for message in json.loads(request.content)["messages"]
        )
        assert envelope.startswith(WRAPPER)
        input_data = read_by([system, envelope])
        assert input_data["preparation"]["documents"] == [
            {"name": "project-brief.txt", "text": "The delivery milestone is Friday."}
        ]
        person = input_data["evidence"][0]
        answer = (
            {"text": "What could you offer instead?"}
            if len(requests) == 1
            else {
                # Every new coach answer carries its overview (``GeneratedFeedback``).
                "overall_assessment": "A clear limit; the alternative is still to offer.",
                "observations": [
                    {
                        "evidence_id": person["id"],
                        "quote": "cannot accept",
                        "criterion": "boundary",
                        "comment": "You stated a clear limit.",
                    }
                ],
                "alternative": "I can offer next week.",
                "next_goal": "Offer one feasible alternative.",
            }
        )
        return httpx.Response(
            200,
            json={
                "id": "inert",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4.1-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(answer)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 7, "total_tokens": 17},
            },
        )

    monkeypatch.setattr(
        model_door,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({"gpt-4.1-mini": CachedModelPrice(0.4, 1.6, 0.1)}, 1, 1),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        model = ChatOpenAI(
            model="gpt-4.1-mini", api_key="inert", http_async_client=http, max_retries=3
        )
        monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
        actor = await _reserve(
            async_engine,
            owner,
            identity,
            RunRequest(
                command_id=uuid4(),
                revision=2,
                purpose="actor",
                text="I cannot accept this deadline.",
            ),
        )
        await _serve(actor, "actor")
        async with AsyncSession(async_engine) as db:
            actor_status = await read_run(db, owner, actor.id)
            assert actor_status.outcome == "answered" and actor_status.decision_available
            assert (
                actor_status.usage_state == "available"
                and actor_status.cost_eur is not None
                and actor_status.cost_eur > 0
            )
            view = await TrainingService(db).read(owner, identity)
            assert len(view.evidence) == 2 and not view.feedback
            stopped = await TrainingControls(db).apply(
                owner,
                identity,
                ControlCommand(command_id=uuid4(), revision=view.revision, action="stop"),
            )
            await db.commit()
        coach = await _reserve(
            async_engine,
            owner,
            identity,
            RunRequest(command_id=uuid4(), revision=stopped.revision, purpose="feedback"),
        )
        await _serve(coach, "feedback")
    async with AsyncSession(async_engine) as db:
        view = await TrainingService(db).read(owner, identity)
        assert len(view.evidence) == 2 and len(view.feedback) == 1
        assert view.feedback[0].feedback.observations[0].quote == "cannot accept"
        assert (await read_run(db, owner, coach.id)).outcome == "answered"
        assert (
            await db.scalar(
                select(func.count()).select_from(Conversation).where(Conversation.user_id == owner)
            )
            == 0
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AgentDecision)
                .where(AgentDecision.user_id == owner)
            )
            == 2
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TokenUsageLog)
                .where(TokenUsageLog.user_id == owner)
            )
            == 2
        )
        batches = (
            await db.scalars(
                select(UsagePersistenceBatch).where(UsagePersistenceBatch.user_id == owner)
            )
        ).all()
        assert batches and all(
            batch.applied_at is not None and "cannot accept" not in batch.envelope
            for batch in batches
        )
    assert len(requests) == 2


async def test_a_rehearsal_longer_than_its_window_reads_its_latest_turns_and_says_so(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The Theatre shares the window (24 Nov 2026): the actor answers from the latest turns,
    # told how many it does not read, and the coach's quotations are held to what it read.
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await _prepare(async_engine, owner)
    said = [
        f"Turn {index}. "
        + "I cannot accept this deadline because the team already ships on Friday. " * 120
        for index in range(3)
    ]
    notes: list[str] = []
    contexts: list[dict[str, object]] = []
    first_turn: dict[str, str] = {}

    async def respond(request: httpx.Request) -> httpx.Response:
        system, human = (message["content"] for message in json.loads(request.content)["messages"])
        note, found, _ = human.partition(WRAPPER)
        assert found
        context = read_by([system, human])
        notes.append(note.strip())
        contexts.append(context)
        evidence = context["evidence"]
        assert isinstance(evidence, list)
        if not first_turn:
            first_turn.update(evidence[0])
        person = [piece for piece in evidence if piece["speaker"] == "person"][-1]
        answer: dict[str, object] = (
            {"text": "What could you offer instead?"}
            if len(contexts) <= len(said)
            else {
                "overall_assessment": "A clear limit; the alternative is still to offer.",
                "observations": [
                    {
                        "evidence_id": person["id"],
                        "quote": "cannot accept",
                        "criterion": "boundary",
                        "comment": "You stated a clear limit.",
                    },
                    # A turn the coach never read cannot be quoted: it is dropped.
                    {
                        "evidence_id": first_turn["id"],
                        "quote": "Turn 0.",
                        "criterion": "boundary",
                        "comment": "An early limit.",
                    },
                ],
                "alternative": "I can offer next week.",
                "next_goal": "Offer one feasible alternative.",
            }
        )
        return httpx.Response(
            200,
            json={
                "id": "inert",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4.1-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(answer)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 7, "total_tokens": 17},
            },
        )

    monkeypatch.setattr(
        model_door,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({"gpt-4.1-mini": CachedModelPrice(0.4, 1.6, 0.1)}, 1, 1),
    )
    # The rooms hold the scene and about one long turn; the outputs are the slots' own.
    actor_out = get_llm_config_for_agent(settings, "theatre_actor").max_tokens
    coach_out = get_llm_config_for_agent(settings, "theatre_feedback").max_tokens
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        model = ChatOpenAI(
            model="gpt-4.1-mini", api_key="inert", http_async_client=http, max_retries=0
        )
        monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
        for text in said:
            async with AsyncSession(async_engine) as db:
                revision = (await TrainingService(db).read(owner, identity)).revision
            actor = await _reserve(
                async_engine,
                owner,
                identity,
                RunRequest(command_id=uuid4(), revision=revision, purpose="actor", text=text),
            )
            await _serve(actor, "actor", actor_out + 9_000)
        async with AsyncSession(async_engine) as db:
            view = await TrainingService(db).read(owner, identity)
            stopped = await TrainingControls(db).apply(
                owner,
                identity,
                ControlCommand(command_id=uuid4(), revision=view.revision, action="stop"),
            )
            await db.commit()
        coach = await _reserve(
            async_engine,
            owner,
            identity,
            RunRequest(command_id=uuid4(), revision=stopped.revision, purpose="feedback"),
        )
        await _serve(coach, "feedback", coach_out + 9_000)
    async with AsyncSession(async_engine) as db:
        view = await TrainingService(db).read(owner, identity)
        assert (await read_run(db, owner, coach.id)).outcome == "answered"
    replies = [piece for piece in view.evidence if piece.speaker == "actor"]
    assert len(replies) == 3
    assert replies[0].omitted_turns == 0 and replies[-1].omitted_turns > 0
    assert notes[:3] == [omitted_note(reply.omitted_turns) for reply in replies]
    (record,) = view.feedback
    assert record.omitted_turns > 0
    assert record.evidence_ids == [piece.id for piece in view.evidence[record.omitted_turns :]]
    assert notes[3] == omitted_note(record.omitted_turns, debrief=True)
    assert [observation.quote for observation in record.feedback.observations] == ["cannot accept"]


async def _active_transactions(engine: AsyncEngine) -> set[tuple[int, datetime]]:
    """Read physical transaction identities in a fresh PostgreSQL statistics snapshot."""
    async with engine.connect() as reader:
        rows = await reader.execute(
            text(
                "SELECT pid, xact_start FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid() "
                "AND backend_type = 'client backend' AND xact_start IS NOT NULL"
            )
        )
        return {(pid, started) for pid, started in rows}


async def _assert_no_transaction_spans_provider_wait(engine: AsyncEngine) -> None:
    """Only the intentional positive control may span two real cancellation-poll periods."""
    async with engine.connect() as control:
        pid, started = (
            await control.execute(text("SELECT pg_backend_pid(), transaction_timestamp()"))
        ).one()
        first = await _active_transactions(engine)
        await asyncio.sleep(2 * TRAINING_CANCEL_POLL_SECONDS)
        second = await _active_transactions(engine)
        assert first & second == {(pid, started)}


async def test_erasure_during_native_wire_has_no_open_transaction_and_joins_before_close(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await _prepare(async_engine, owner)
    entered, joined = asyncio.Event(), asyncio.Event()
    sends: list[httpx.Request] = []

    async def wire(request: httpx.Request) -> httpx.Response:
        sends.append(request)
        entered.set()
        try:
            await asyncio.Event().wait()
            raise AssertionError("Provider must be cancelled")
        finally:
            joined.set()

    monkeypatch.setattr(
        model_door,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({"gpt-4.1-mini": CachedModelPrice(0.4, 1.6, 0.1)}, 1, 1),
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(wire)) as http:
        model = ChatOpenAI(
            model="gpt-4.1-mini", api_key="inert", http_async_client=http, max_retries=3
        )
        monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
        producer = await _reserve(
            async_engine,
            owner,
            identity,
            RunRequest(command_id=uuid4(), revision=2, purpose="actor", text="I need to decline."),
        )
        task = asyncio.create_task(_serve(producer, "actor"))
        try:
            await asyncio.wait_for(entered.wait(), timeout=10)
            await _assert_no_transaction_spans_provider_wait(async_engine)
            async with AsyncSession(async_engine) as db:
                execution = await db.get(TrainingExecution, producer.id)
                assert execution is not None and execution.closed_at is None
                await TrainingService(db).delete(
                    owner, identity, RevisionCommand(command_id=uuid4(), revision=3)
                )
                await db.commit()
            await asyncio.wait_for(task, timeout=10)
            async with AsyncSession(async_engine) as db:
                status = await read_run(db, owner, producer.id)
                assert (
                    joined.is_set() and status.phase == "closed" and status.outcome == "cancelled"
                )
                assert status.usage_state == "unavailable" and status.cost_eur is None
            assert len(sends) == 1
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize("search_status", [200, 503])
async def test_query_lookup_and_actor_use_native_ledgers_per_repetition(
    search_status: int,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed public read retains its paid query cost, without claiming usable facts."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "searxng_url", "http://inert-search.invalid")
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await _prepare(async_engine, owner, research_during=True)
    requests: list[httpx.Request] = []

    async def answer_model(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        messages = json.loads(request.content)["messages"]
        private = json.dumps(
            read_by(message["content"] for message in messages), ensure_ascii=False
        )
        if len(requests) == 1:
            assert '"research_input"' in private and "Project estimation" in private
            answer = {"query": "project estimation practices"}
        else:
            assert "planning/source" in private and "Delivery guidance" in private
            answer = {"text": "Which estimate can you commit to?"}
        return httpx.Response(
            200,
            json={
                "id": "inert",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4.1-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(answer)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 7, "total_tokens": 17},
            },
        )

    def answer_search(request: httpx.Request) -> httpx.Response:
        assert request.url.params["q"] == "project estimation practices"
        return httpx.Response(
            search_status,
            json={
                "results": [
                    {
                        "title": "Planning",
                        "url": "https://example.org/planning/source",
                        "content": "Delivery guidance",
                    }
                ]
            },
        )

    monkeypatch.setattr(
        model_door,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({"gpt-4.1-mini": CachedModelPrice(0.4, 1.6, 0.1)}, 1, 1),
    )
    native = SearXNGClient(user_id=owner)
    native._http = httpx.AsyncClient(transport=httpx.MockTransport(answer_search))
    monkeypatch.setattr(instance_search, "SearXNGClient", lambda **kwargs: native)
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer_model)) as http:
        model = ChatOpenAI(model="gpt-4.1-mini", api_key="inert", http_async_client=http)
        monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
        research = await _reserve(
            async_engine,
            owner,
            identity,
            RunRequest(
                command_id=uuid4(), revision=2, purpose="research_during", text="Project estimation"
            ),
        )
        await _serve(research, "research_during")
        async with AsyncSession(async_engine) as db:
            view = await TrainingService(db).read(owner, identity)
            result = await read_run(db, owner, research.id)
            assert view.usage.recorded_runs == 1 and view.usage.cost_eur > 0
            assert view.usage.prompt_tokens == 10 and view.usage.completion_tokens == 7
            assert not view.evidence
            assert result.usage_state == "available" and result.decision_available
            assert result.outcome == ("answered" if search_status == 200 else "failed")
            assert view.research[-1].status == ("used" if search_status == 200 else "unavailable")
            await db.commit()
        if search_status == 200:
            actor = await _reserve(
                async_engine,
                owner,
                identity,
                RunRequest(
                    command_id=uuid4(),
                    revision=view.revision,
                    purpose="actor",
                    text="Project estimation",
                ),
            )
            await _serve(actor, "actor")
            async with AsyncSession(async_engine) as db:
                view = await TrainingService(db).read(owner, identity)
                assert view.usage.recorded_runs == 2 and view.usage.prompt_tokens == 20
                assert [piece.text for piece in view.evidence] == [
                    "Project estimation",
                    "Which estimate can you commit to?",
                ]
    assert len(requests) == (2 if search_status == 200 else 1)
    assert native._http is None
