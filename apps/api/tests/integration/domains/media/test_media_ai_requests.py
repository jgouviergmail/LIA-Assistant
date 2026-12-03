"""PostgreSQL owns a gesture even when Redis, its worker or an acknowledgement disappears."""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from prometheus_client import REGISTRY
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.exceptions import BaseAPIException
from src.core.llm_usage import LLMUsage
from src.domains.media.ai import request_results, requests
from src.domains.media.ai.errors import MEDIA_AI_PAUSED, MEDIA_AI_QUOTA, refuse
from src.domains.media.ai.request_context import RequestOwner, current_request
from src.domains.media.ai.request_identity import request_digest
from src.domains.media.ai.request_models import MediaAIRequest
from src.domains.media.ai.request_schemas import ResponseOrigin, SettledState
from src.domains.media.ai.schemas import WhyAnswer, WhyResponse, WorkRequest
from src.domains.users.models import User
from src.infrastructure.observability.table_volume_metrics import sync_media_receipt_volume
from tests.helpers.committed_users import commit_owner
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


@pytest.fixture
async def receipt_store(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Redis]:
    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    async with Redis.from_url(url, decode_responses=True) as cache:

        async def current() -> Redis:
            return cache

        monkeypatch.setattr(requests, "get_db_context", session)
        monkeypatch.setattr(request_results, "get_redis_cache", current)
        yield cache


async def test_sixty_four_deliveries_have_one_owner_and_redis_is_not_authority(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    request = WorkRequest(request_id=uuid4(), film=42)
    digest = request_digest("why", request)
    admissions = await asyncio.gather(
        *(
            requests.admit_media_request(account, request.request_id, digest, "why")
            for _ in range(64)
        )
    )
    owners = [item.owner for item in admissions if item.owner is not None]
    assert len(owners) == 1
    owner = owners[0]
    assert await requests.settle_media_request(owner, "succeeded", cost_known=True, origin="held")
    result = WhyResponse(answer=WhyAnswer(brief="Private answer"), held=True)
    await request_results.keep_result(account, request.request_id, result)
    read = await requests.read_media_request(account, request.request_id)
    assert read.result == result and read.cost_known and read.replayed
    await receipt_store.delete(request_results.result_key(account, request.request_id))
    replay = await requests.admit_media_request(account, request.request_id, digest, "why")
    assert replay.owner is None and replay.status.state == "succeeded"
    assert not replay.status.result_available
    async with AsyncSession(async_engine) as db:
        rows = (
            await db.scalars(select(MediaAIRequest).where(MediaAIRequest.user_id == account))
        ).all()
        assert len(rows) == 1 and rows[0].request_digest != digest
        await sync_media_receipt_volume(db)
    assert REGISTRY.get_sample_value("media_ai_receipt_rows") == 1
    assert (REGISTRY.get_sample_value("media_ai_receipt_bytes") or 0) > 0


async def test_mismatch_and_other_account_cannot_borrow_authority(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    first = await commit_owner(async_engine, committed_user_ids)
    second = await commit_owner(async_engine, committed_user_ids)
    gesture = uuid4()
    a = await requests.admit_media_request(first, gesture, "a", "why")
    assert a.owner is not None
    with pytest.raises(BaseAPIException):
        await requests.admit_media_request(first, gesture, "b", "why")
    with pytest.raises(BaseAPIException):
        await requests.read_media_request(second, gesture)
    b = await requests.admit_media_request(second, gesture, "b", "why")
    assert b.owner is not None and b.owner.token != a.owner.token
    assert not await requests.settle_media_request(replace(a.owner, token=uuid4()), "succeeded")


async def test_expiry_never_transfers_and_only_original_owner_can_close_late(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    gesture = uuid4()
    admitted = await requests.admit_media_request(account, gesture, "a", "why")
    assert admitted.owner is not None
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(MediaAIRequest)
            .where(MediaAIRequest.user_id == account)
            .values(deadline=datetime.now(UTC) - timedelta(seconds=1))
        )
        await db.commit()
    assert (await requests.read_media_request(account, gesture)).state == "unknown"
    assert (await requests.admit_media_request(account, gesture, "a", "why")).owner is None
    assert await requests.settle_media_request(admitted.owner, "succeeded", cost_known=False)
    assert not await requests.settle_media_request(admitted.owner, "failed")
    assert (await requests.read_media_request(account, gesture)).state == "succeeded"


async def test_cancelled_work_holds_no_transaction_and_cannot_replay(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    request = WorkRequest(request_id=uuid4(), film=42)
    entered = asyncio.Event()
    calls = 0

    async def work() -> WhyResponse:
        nonlocal calls
        calls += 1
        entered.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    running = asyncio.create_task(requests.run_media_request(account, request, "why", work))
    await asyncio.wait_for(entered.wait(), 10)
    async with AsyncSession(async_engine) as db:
        idle = await db.scalar(
            text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND state='idle in transaction' AND pid<>pg_backend_pid()"
            )
        )
        assert idle == 0
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    replay = await requests.run_media_request(account, request, "why", work)
    assert replay.state == "unknown" and calls == 1


async def test_replay_does_not_resolve_a_changed_or_broken_model_configuration(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    gesture = uuid4()
    original = await requests.admit_media_request(account, gesture, "input", "why")
    assert original.owner is not None

    def broken(operation: str) -> None:
        raise AssertionError("A replay consulted mutable configuration")

    monkeypatch.setattr(requests, "request_config", broken)
    replay = await requests.admit_media_request(account, gesture, "input", "why")
    assert replay.owner is None and replay.status.deadline == original.status.deadline


@pytest.mark.parametrize("acknowledged", [False, True])
async def test_admission_commit_failure_never_dispatches(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    acknowledged: bool,
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    request = WorkRequest(request_id=uuid4(), film=42)
    original_session = requests.get_db_context

    @asynccontextmanager
    async def broken_commit() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            yield db
            if acknowledged:
                await db.commit()
            else:
                await db.rollback()
            raise ConnectionError("commit acknowledgement lost")

    calls = 0

    async def work() -> WhyResponse:
        nonlocal calls
        calls += 1
        return WhyResponse(answer=WhyAnswer(brief="Safe"), held=True)

    monkeypatch.setattr(requests, "get_db_context", broken_commit)
    with pytest.raises(ConnectionError):
        await requests.run_media_request(account, request, "why", work)
    assert calls == 0
    monkeypatch.setattr(requests, "get_db_context", original_session)
    replay = await requests.run_media_request(account, request, "why", work)
    assert calls == (0 if acknowledged else 1)
    assert replay.state == ("admitted" if acknowledged else "succeeded")


async def test_cancel_during_result_commit_finishes_the_owned_receipt(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    request = WorkRequest(request_id=uuid4(), film=42)
    original_settle = requests.settle_media_request
    entered, finish = asyncio.Event(), asyncio.Event()

    async def slow_settle(
        owner: RequestOwner,
        outcome: SettledState,
        *,
        cost_known: bool = False,
        usage: LLMUsage | None = None,
        origin: ResponseOrigin | None = None,
        error_code: str | None = None,
    ) -> bool:
        entered.set()
        await finish.wait()
        return await original_settle(
            owner, outcome, cost_known=cost_known, usage=usage, origin=origin, error_code=error_code
        )

    async def work() -> WhyResponse:
        return WhyResponse(answer=WhyAnswer(brief="Finished"), held=True)

    monkeypatch.setattr(requests, "settle_media_request", slow_settle)
    running = asyncio.create_task(requests.run_media_request(account, request, "why", work))
    await asyncio.wait_for(entered.wait(), 10)
    running.cancel()
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await running
    assert (await requests.read_media_request(account, request.request_id)).state == "succeeded"


async def test_sixty_four_full_requests_dispatch_one_paid_effect_and_retain_its_run(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    request = WorkRequest(request_id=uuid4(), film=42)
    calls: list[str] = []

    async def work() -> WhyResponse:
        execution = current_request()
        assert execution is not None
        await requests.stamp_request_facts(execution.owner, "Frozen private facts", "schema")
        calls.append(execution.owner.run_id)
        execution.sent = True
        return WhyResponse(
            answer=WhyAnswer(brief="Once"), usage=LLMUsage(tokens_in=3, tokens_out=1, cost_eur=0.01)
        )

    answers = await asyncio.gather(
        *(requests.run_media_request(account, request, "why", work) for _ in range(64))
    )
    assert len(calls) == 1 and sum(not answer.replayed for answer in answers) == 1
    result = await requests.read_media_request(account, request.request_id)
    assert result.cost_known and result.original_usage is not None
    assert result.original_usage.cost_eur == 0.01
    async with AsyncSession(async_engine) as db:
        row = await db.scalar(select(MediaAIRequest).where(MediaAIRequest.user_id == account))
        assert row is not None and row.run_id == calls[0] and row.facts_digest is not None
    key = request_results.result_key(account, request.request_id)
    await receipt_store.pexpire(key, 1500)
    await requests.read_media_request(account, request.request_id)
    assert 0 < await receipt_store.pttl(key) <= 1500


@pytest.mark.parametrize("sent", [False, True])
async def test_source_failure_or_unknown_paid_outcome_is_never_relaunched(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    sent: bool,
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    request = WorkRequest(request_id=uuid4(), film=42)
    calls = 0

    async def work() -> WhyResponse:
        nonlocal calls
        calls += 1
        execution = current_request()
        assert execution is not None
        execution.sent = sent
        if sent:
            execution.usage = LLMUsage(tokens_in=5, tokens_out=2, cost_eur=0.02)
        raise RuntimeError("Source or billing refusal")

    with pytest.raises(RuntimeError):
        await requests.run_media_request(account, request, "why", work)
    replay = await requests.run_media_request(account, request, "why", work)
    assert replay.state == ("unknown" if sent else "failed")
    assert replay.cost_known is not sent and calls == 1
    assert bool(replay.original_usage) is sent


async def test_redis_outage_loses_only_replay_answer_and_account_deletion_cascades(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    request = WorkRequest(request_id=uuid4(), film=42)
    calls = 0

    async def unavailable() -> Redis:
        raise RedisConnectionError("offline")

    async def work() -> WhyResponse:
        nonlocal calls
        calls += 1
        return WhyResponse(answer=WhyAnswer(brief="Finished during outage"), held=True)

    monkeypatch.setattr(request_results, "get_redis_cache", unavailable)
    response = await requests.run_media_request(account, request, "why", work)
    assert response.result_available and response.result is not None
    replay = await requests.run_media_request(account, request, "why", work)
    assert not replay.result_available and replay.state == "succeeded" and calls == 1
    async with AsyncSession(async_engine) as db:
        await db.execute(delete(User).where(User.id == account))
        await db.commit()
        assert (
            await db.scalar(select(MediaAIRequest.id).where(MediaAIRequest.user_id == account))
            is None
        )


@pytest.mark.parametrize("code", [MEDIA_AI_QUOTA, MEDIA_AI_PAUSED])
async def test_innermost_usage_refusal_is_known_unspent_not_an_unknown_vendor_outcome(
    receipt_store: Redis,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    code: str,
) -> None:
    account = await commit_owner(async_engine, committed_user_ids)
    request = WorkRequest(request_id=uuid4(), film=42)

    async def work() -> WhyResponse:
        execution = current_request()
        assert execution is not None
        execution.sent = True  # Dispatch was claimed, the inner native usage guard refused.
        refuse(code)

    with pytest.raises(BaseAPIException):
        await requests.run_media_request(account, request, "why", work)
    outcome = await requests.read_media_request(account, request.request_id)
    assert outcome.state == "failed" and outcome.cost_known and outcome.original_usage is None
