"""Paid embedding results reach real ledgers once, including after a turn ends."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import NoReturn
from uuid import UUID, uuid4

import pytest
from google.genai.errors import ServerError
from langchain_google_genai._common import GoogleGenerativeAIError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.context import current_tracker
from src.core.exceptions import UsageLimitExceededError
from src.domains.chat.models import TokenUsageLog, UserStatistics
from src.domains.chat.service import TrackingContext
from src.domains.rag_spaces import embedding, retrieval
from src.domains.rag_spaces.models import RAGSpace
from src.domains.usage_limits.models import InstanceDailyBudget, UserUsageLimit
from src.domains.usage_limits.service import UsageLimitService
from src.infrastructure.cache import pricing_cache
from src.infrastructure.llm.embedding_context import (
    get_embedding_context,
    persist_embedding_tokens,
    restore_embedding_context,
    set_embedding_context,
)
from src.infrastructure.llm.gemini_embeddings import GeminiRetrievalEmbeddings
from tests.helpers.committed_users import commit_owner
from tests.helpers.embedding_transport import EmbeddingTransport, embedding_client
from tests.integration.domains.rag_spaces.test_embedding_spend_bounds import budgets as budgets

pytestmark = pytest.mark.integration
_MODEL = "synthetic-embedding-model"


@pytest.mark.parametrize("ceiling", ["account", "instance"])
async def test_filed_embedding_spend_blocks_the_next_paid_query(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    accounting: None,
    budgets: None,
    monkeypatch: pytest.MonkeyPatch,
    ceiling: str,
) -> None:
    """Use actual ledgers and Redis invalidation, not a mocked quota verdict."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        if ceiling == "account":
            db.add(UserUsageLimit(user_id=owner, cost_limit_absolute=Decimal("0.05")))
            await db.commit()
        else:
            spent = await db.scalar(
                select(InstanceDailyBudget.spent_cost_eur).where(
                    InstanceDailyBudget.utc_day == datetime.now(UTC).date()
                )
            )
            monkeypatch.setattr(
                settings, "instance_daily_budget_eur", (spent or Decimal(0)) + Decimal("0.05")
            )
    transport = EmbeddingTransport()

    def client(model: str, dimensions: int | None = None) -> GeminiRetrievalEmbeddings:
        assert dimensions is not None
        return embedding_client(transport, model, dimensions)

    monkeypatch.setattr(embedding, "get_rag_embeddings_for_model", client)
    run_id = f"synthetic-budget-{uuid4()}"
    set_embedding_context(str(owner), "embedding-test", run_id=run_id)
    try:
        assert (await UsageLimitService.check_user_allowed(owner)).allowed
        # The existing estimator counts 796 ASCII characters as 200 tokens.
        await embedding.embed_rag_query_cached(uuid4().hex + "x" * 764, _MODEL, 2)
        assert not (await UsageLimitService.check_user_allowed(owner)).allowed
        with pytest.raises(UsageLimitExceededError):
            await embedding.embed_rag_query_cached(f"second-{uuid4()}", _MODEL, 2)
        assert len(transport.requests) == 1
        async with AsyncSession(async_engine) as db:
            assert (
                await db.scalar(
                    select(func.sum(TokenUsageLog.prompt_tokens)).where(
                        TokenUsageLog.run_id == run_id
                    )
                )
                == 200
            )
    finally:
        TrackingContext.cleanup_run_records(run_id)


@pytest.mark.parametrize("outcome", ["permanent", "retry", "cancel", "account", "instance"])
async def test_actual_sdk_subrequests_settle_each_success_before_the_next_request(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    accounting: None,
    budgets: None,
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
) -> None:
    """Partial SDK success reaches real ledgers and closes either exhausted ceiling."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        if outcome == "account":
            db.add(UserUsageLimit(user_id=owner, cost_limit_absolute=Decimal("0.05")))
            await db.commit()
        elif outcome == "instance":
            spent = await db.scalar(
                select(InstanceDailyBudget.spent_cost_eur).where(
                    InstanceDailyBudget.utc_day == datetime.now(UTC).date()
                )
            )
            monkeypatch.setattr(
                settings, "instance_daily_budget_eur", (spent or Decimal(0)) + Decimal("0.05")
            )
    transport = EmbeddingTransport()
    if outcome == "permanent":
        transport.failures[2] = ValueError("synthetic definitive refusal")
    elif outcome == "cancel":
        transport.failures[2] = asyncio.CancelledError()
    elif outcome == "retry":
        transport.failures[2] = ServerError(503, {"error": {"message": "synthetic refusal"}})
    monkeypatch.setattr(settings, "embedding_retry_backoff_factor", 0.0)
    run_id = f"synthetic-sdk-{uuid4()}"
    set_embedding_context(str(owner), "sdk-accounting", run_id=run_id)
    texts = ["word " * (1000 + index) for index in range(18)]
    try:
        client = embedding_client(transport)
        if outcome == "retry":
            assert len(await client.aembed_documents(texts)) == len(texts)
            assert transport.requests.count(transport.requests[0]) == 1
        elif outcome in {"account", "instance"}:
            with pytest.raises(UsageLimitExceededError):
                await client.aembed_documents(texts)
            assert len(transport.requests) == 1
        else:
            with pytest.raises(
                asyncio.CancelledError if outcome == "cancel" else GoogleGenerativeAIError
            ):
                await client.aembed_documents(texts)
            assert len(transport.requests) == 2
        async with AsyncSession(async_engine) as db:
            rows = list(
                await db.scalars(select(TokenUsageLog).where(TokenUsageLog.run_id == run_id))
            )
            assert len(rows) == len(transport.succeeded) > 0
            assert all(row.user_id == owner and row.cost_eur > 0 for row in rows)
            # Independent ASCII count over only the texts the wire answered;
            # refused and never-sent batches must contribute no invented usage.
            expected = sum(len(text) // 4 + 1 for batch in transport.succeeded for text in batch)
            assert sum(row.prompt_tokens for row in rows) == expected
            stats = await db.scalar(select(UserStatistics).where(UserStatistics.user_id == owner))
            assert stats is not None and stats.total_prompt_tokens == expected
    finally:
        TrackingContext.cleanup_run_records(run_id)


@pytest.fixture
def accounting(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Only replace provider tariffs and ambient identity; all ledger writes are real."""
    monkeypatch.setattr(
        pricing_cache,
        "_local_cache",
        pricing_cache.PricingCacheData(
            {_MODEL: pricing_cache.CachedModelPrice(1000, 0, 0)}, 0.5, 0
        ),
    )
    previous = get_embedding_context()
    token = current_tracker.set(None)
    restore_embedding_context(None)
    try:
        yield
    finally:
        restore_embedding_context(previous)
        current_tracker.reset(token)
        embedding.reset_rag_embeddings()


@pytest.mark.parametrize("tracked", [False, True])
async def test_paid_embedding_keeps_its_start_day_and_is_filed_once(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    accounting: None,
    tracked: bool,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    run_id = f"synthetic-embedding-{uuid4()}"
    started = datetime.now(UTC).replace(hour=23, minute=59, second=50, microsecond=0) - timedelta(
        days=1
    )
    tracker = TrackingContext(run_id, owner, "embedding-test", None)
    set_embedding_context(str(owner), "embedding-test", run_id=run_id)

    async def record() -> None:
        await persist_embedding_tokens(
            _MODEL, 200, 0.2, "embed_query", duration_ms=12, started_at=started.timestamp()
        )

    try:
        if tracked:
            async with tracker:
                await record()
                await tracker.commit()
        else:
            await record()
        async with AsyncSession(async_engine) as db:
            rows = list(
                await db.scalars(select(TokenUsageLog).where(TokenUsageLog.run_id == run_id))
            )
            assert len(rows) == 1
            assert rows[0].prompt_tokens == 200
            assert rows[0].cost_eur == Decimal("0.1")
            assert rows[0].created_at == started
            assert rows[0].latency_ms == 12
            stats = await db.scalar(select(UserStatistics).where(UserStatistics.user_id == owner))
            assert stats is not None and stats.total_prompt_tokens == 200
    finally:
        TrackingContext.cleanup_run_records(run_id)


async def test_shared_query_bills_after_initiating_turn_is_cancelled(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    accounting: None,
    budgets: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A shielded call can outlive its tracker scope; its known bill must still land."""
    owner = await commit_owner(async_engine, committed_user_ids)
    run_id = f"synthetic-cancelled-{uuid4()}"
    tracker = TrackingContext(run_id, owner, "embedding-test", None)
    started, release = asyncio.Event(), asyncio.Event()

    async def provider(texts: list[str]) -> None:
        started.set()
        await release.wait()

    transport = EmbeddingTransport(before_response=provider)

    def client(model: str, dimensions: int | None = None) -> GeminiRetrievalEmbeddings:
        assert dimensions is not None
        return embedding_client(transport, model, dimensions)

    monkeypatch.setattr(embedding, "get_rag_embeddings_for_model", client)
    query = f"synthetic-query-{uuid4()}"

    async def turn() -> None:
        async with tracker:
            await embedding.embed_rag_query_cached(query, _MODEL, 2)

    task = asyncio.create_task(turn())
    joiner: asyncio.Task[list[float]] | None = None
    try:
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        joiner = asyncio.create_task(embedding.embed_rag_query_cached(query, _MODEL, 2))
        await asyncio.sleep(0)
        release.set()
        assert await joiner == [float(len(query)), 0.0]
        # Repeated cache reads spend nothing, even after the account is paused.
        from tests.integration.domains.rag_spaces.test_embedding_spend_bounds import _block

        await _block(async_engine, owner, "account")
        set_embedding_context(str(owner), "embedding-test")
        assert await embedding.embed_rag_query_cached(query, _MODEL, 2) == [float(len(query)), 0.0]
        assert len(transport.requests) == 1
        async with AsyncSession(async_engine) as db:
            count = await db.scalar(
                select(func.count())
                .select_from(TokenUsageLog)
                .where(TokenUsageLog.run_id == run_id)
            )
            assert count == 1, "the shielded embedding completed after its tracker had exited"
    finally:
        release.set()
        await asyncio.gather(
            task, *([joiner] if joiner is not None else []), return_exceptions=True
        )
        TrackingContext.cleanup_run_records(run_id)


async def test_cancellation_during_known_bill_does_not_drop_tokens(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    accounting: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    run_id = f"synthetic-settle-{uuid4()}"
    tracker = TrackingContext(run_id, owner, "embedding-test", None)
    returned = asyncio.Event()
    client = GeminiRetrievalEmbeddings(model=_MODEL, key_resolver=lambda: "synthetic-key")

    async def provider() -> list[float]:
        returned.set()
        return [1.0, 0.0]

    # The tracker lock is the real accounting boundary, not a replacement ledger.
    await tracker._lock.acquire()
    try:
        async with tracker:
            task = asyncio.create_task(client._attempt(provider, 200, "embed_query"))
            await asyncio.wait_for(returned.wait(), 5)
            task.cancel()
            await asyncio.sleep(0)
            tracker._lock.release()
            with pytest.raises(asyncio.CancelledError):
                await task
        async with AsyncSession(async_engine) as db:
            assert (
                await db.scalar(
                    select(func.sum(TokenUsageLog.prompt_tokens)).where(
                        TokenUsageLog.run_id == run_id
                    )
                )
                == 200
            )
    finally:
        if tracker._lock.locked():
            tracker._lock.release()
        TrackingContext.cleanup_run_records(run_id)


@pytest.mark.parametrize("system_only", [False, True])
@pytest.mark.parametrize("failed", [False, True])
async def test_nested_retrieval_restores_the_owner_of_the_next_paid_embedding(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    accounting: None,
    monkeypatch: pytest.MonkeyPatch,
    system_only: bool,
    failed: bool,
) -> None:
    """A nested empty/failed lookup must not charge the caller's next bill to nobody."""
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        db.add(
            RAGSpace(
                user_id=None if system_only else owner,
                name=f"synthetic-scope-{uuid4()}",
                is_system=system_only,
                is_active=True,
            )
        )
        await db.commit()
    run_id = f"synthetic-nested-{uuid4()}"
    set_embedding_context(str(owner), "outer-operation", run_id=run_id)
    outer = get_embedding_context()

    async def refuse(*args: object, **kwargs: object) -> NoReturn:
        raise RuntimeError("synthetic lookup refusal")

    try:
        if failed:
            monkeypatch.setattr(retrieval, "_consistent_search", refuse)
            with pytest.raises(RuntimeError, match="synthetic lookup refusal"):
                await retrieval.retrieve_rag_context(owner, "synthetic", system_only=system_only)
        else:
            await retrieval.retrieve_rag_context(owner, "synthetic", system_only=system_only)
        assert get_embedding_context() is outer
        await persist_embedding_tokens(_MODEL, 200, 0.2, "embed_query")
        async with AsyncSession(async_engine) as db:
            row = await db.scalar(select(TokenUsageLog).where(TokenUsageLog.run_id == run_id))
            assert row is not None and row.user_id == owner and row.prompt_tokens == 200
    finally:
        TrackingContext.cleanup_run_records(run_id)
