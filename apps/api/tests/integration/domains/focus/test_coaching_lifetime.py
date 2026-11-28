"""A native provider wait owns no SQL transaction and joins before capacity closes."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from langchain_openai import ChatOpenAI
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.requests import Request
from starlette.types import Message

from src.core.config import settings
from src.domains.chat.service import TrackingContext
from src.domains.focus import coach, runner
from src.domains.focus.attempt_models import FocusExecution
from src.domains.focus.attempt_schemas import CoachRequest
from src.domains.focus.attempts import AttemptReservation, FocusAttempts
from src.domains.focus.coach import InvocationFacts
from src.domains.focus.coach_config import coach_config
from src.domains.focus.schemas import CreateInterval, FocusCommand
from src.domains.focus.service import FocusService
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_cross_worker_erasure_cancels_the_native_wire_without_holding_a_transaction(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "focus_coaching_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    entered, provider_joined = asyncio.Event(), asyncio.Event()
    sends: list[httpx.Request] = []

    @asynccontextmanager
    async def transaction() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    async def wire(request: httpx.Request) -> httpx.Response:
        sends.append(request)
        entered.set()
        try:
            await asyncio.Event().wait()
            raise AssertionError("the provider must be cancelled")
        finally:
            provider_joined.set()

    async def finish(
        reservation: AttemptReservation,
        tracker: TrackingContext,
        facts: InvocationFacts,
        started_at: datetime,
        outcome: str,
    ) -> None:
        # Accounting recovery has its own real-SQL tests. Here no usage was received.
        assert provider_joined.is_set() and facts.dispatched and not facts.usage_known
        async with transaction() as db:
            await FocusAttempts(db).close(
                reservation, outcome=outcome, usage_state="unavailable", decision_available=False
            )

    monkeypatch.setattr(coach, "get_db_context", transaction)
    monkeypatch.setattr(runner, "get_db_context", transaction)
    monkeypatch.setattr(runner, "_finish", finish)
    monkeypatch.setattr(coach, "enforce_usage_limit", AsyncMock())
    snapshot = coach_config().model_copy(update={"model": "gpt-4.1-mini", "context_window": 128000})
    monkeypatch.setattr(
        coach,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({"gpt-4.1-mini": CachedModelPrice(0, 0, 0)}, 1, 1),
    )
    messages: asyncio.Queue[Message] = asyncio.Queue()
    request = Request({"type": "http", "method": "POST", "path": "/focus"}, messages.get)
    async with httpx.AsyncClient(transport=httpx.MockTransport(wire)) as client:
        model = ChatOpenAI(
            model="gpt-4.1-mini", api_key="inert", http_async_client=client, max_retries=3
        )
        monkeypatch.setattr(coach, "get_llm", lambda *args, **kwargs: model)
        async with transaction() as db:
            service = FocusService(db)
            grant = await service.grant(owner)
            await service.create(
                owner,
                CreateInterval(
                    command_id=uuid4(), resource_id=grant.resource_id, grant=grant.grant
                ),
            )
            identity, reservation = await FocusAttempts(db).reserve(
                owner,
                grant.resource_id,
                CoachRequest(
                    command_id=uuid4(),
                    revision=1,
                    purpose="prepare",
                    selected_text="Fictional work",
                    consent=True,
                ),
            )
        assert reservation is not None
        task = asyncio.create_task(runner.serve_coach(reservation, "en", snapshot, request))
        try:
            await asyncio.wait_for(entered.wait(), timeout=5)
            async with transaction() as db:
                held = await db.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() AND state = 'idle in transaction'"
                    )
                )
                assert held == 0
                execution = await db.get(FocusExecution, identity)
                assert execution is not None and execution.closed_at is None
                await FocusService(db).command(
                    owner,
                    grant.resource_id,
                    FocusCommand(command_id=uuid4(), revision=1, action="delete"),
                )
            await asyncio.wait_for(task, timeout=5)
            assert len(sends) == 1 and provider_joined.is_set()
            async with transaction() as db:
                execution = await db.scalar(
                    select(FocusExecution).where(FocusExecution.id == identity)
                )
                assert execution is not None and execution.closed_at is not None
                assert execution.outcome == "cancelled"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            async with transaction() as db:
                await db.execute(delete(FocusExecution).where(FocusExecution.user_id == owner))


async def test_cancellation_before_producer_entry_closes_as_not_sent(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "focus_coaching_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)

    @asynccontextmanager
    async def transaction() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine) as db:
            yield db
            await db.commit()

    monkeypatch.setattr(runner, "get_db_context", transaction)
    async with transaction() as db:
        grant = await FocusService(db).grant(owner)
        await FocusService(db).create(
            owner,
            CreateInterval(command_id=uuid4(), resource_id=grant.resource_id, grant=grant.grant),
        )
        identity, reservation = await FocusAttempts(db).reserve(
            owner,
            grant.resource_id,
            CoachRequest(
                command_id=uuid4(),
                revision=1,
                purpose="prepare",
                selected_text="Fictional task",
                consent=True,
            ),
        )
    assert reservation is not None
    entered = asyncio.Event()
    producer = asyncio.create_task(runner._run_request(reservation, "en", coach_config(), entered))
    producer.cancel()  # Before the event loop can enter the coroutine.
    messages: asyncio.Queue[Message] = asyncio.Queue()
    request = Request({"type": "http", "method": "POST", "path": "/focus"}, messages.get)
    disconnected = asyncio.create_task(runner._disconnected(request))
    disconnected.cancel()
    try:
        await runner._join_request(producer, disconnected, reservation, entered)
        assert not entered.is_set() and producer.cancelled() and disconnected.cancelled()
        async with transaction() as db:
            execution = await db.get(FocusExecution, identity)
            assert execution is not None and execution.closed_at is not None
            assert execution.dispatched_at is None and execution.usage_state == "not_sent"
            assert execution.outcome == "not_sent"
    finally:
        await asyncio.gather(producer, disconnected, return_exceptions=True)
        async with transaction() as db:
            await db.execute(delete(FocusExecution).where(FocusExecution.user_id == owner))
