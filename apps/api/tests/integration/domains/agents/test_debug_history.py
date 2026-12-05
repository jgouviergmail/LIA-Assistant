"""Independent commits prove scope isolation and truthful, read-only accounting snapshots."""

from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import DEBUG_OBSERVATION_HISTORY_ROWS
from src.core.exceptions import ResourceNotFoundError
from src.domains.agents.api.debug_history import DebugHistoryRepository
from src.domains.chat.models import MessageTokenSummary, TokenUsageLog
from tests.fixtures.persisted_runtimes import admitted_runtime, persist_runtime_targets

pytestmark = pytest.mark.integration


async def test_history_checks_run_target_before_reading_any_bill(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    first, other = await persist_runtime_targets(async_engine, committed_user_ids, count=2)
    async with admitted_runtime(async_engine, first) as admission:
        async with AsyncSession(async_engine) as db:
            repo = DebugHistoryRepository(db)
            for wrong in (
                other,
                replace(first, revision=first.revision + 1),
                replace(first, id=uuid4()),
            ):
                with pytest.raises(ResourceNotFoundError):
                    await repo.read_run(wrong, admission.run_id)
            snapshot = await repo.read_run(first, admission.run_id)
            assert snapshot.billing is None
            assert snapshot.invocations.total == 1
            assert snapshot.calls.total == 0
            assert snapshot.decisions.total == 0
            assert not db.new and not db.dirty and not db.deleted


async def test_late_bills_reconcile_without_repricing_or_counting_cache_twice(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    async with admitted_runtime(async_engine, target) as admission:
        async with AsyncSession(async_engine) as writer:
            writer.add(
                MessageTokenSummary(
                    user_id=target.owner_id,
                    conversation_id=target.id,
                    session_id="test",
                    run_id=admission.run_id,
                    total_prompt_tokens=100,
                    total_completion_tokens=20,
                    total_cached_tokens=70,
                    total_cost_eur=Decimal("0.123456"),
                    google_api_cost_eur=Decimal("0.010000"),
                    image_generation_cost_eur=Decimal("0.2"),
                    tts_cost_eur=Decimal("0.03"),
                )
            )
            writer.add(
                TokenUsageLog(
                    user_id=target.owner_id,
                    run_id=admission.run_id,
                    node_name="response",
                    model_name="synthetic",
                    prompt_tokens=100,
                    completion_tokens=20,
                    cached_tokens=70,
                    cache_write_tokens=10,
                    cache_write_extended_tokens=5,
                    cost_eur=Decimal("0.123456"),
                    status="error",
                    failure_kind="timeout",
                    temperature=None,
                    latency_ms=None,
                )
            )
            await writer.commit()
        async with AsyncSession(async_engine) as reader:
            snapshot = await DebugHistoryRepository(reader).read_run(target, admission.run_id)
            assert snapshot.billing is not None
            assert snapshot.billing["billed_cost_eur"] == "0.363456"
            assert snapshot.billing["tokens_in"] == 100
            assert snapshot.billing["tokens_cache"] == 70
            assert snapshot.calls.rows[0]["cache_write_extended_tokens"] == 5
            assert snapshot.calls.rows[0]["temperature"] is None
            assert snapshot.calls.rows[0]["latency_ms"] is None
            assert snapshot.calls.rows[0]["status"] == "error"
        async with AsyncSession(async_engine) as writer:
            writer.add(
                TokenUsageLog(
                    user_id=target.owner_id,
                    run_id=admission.run_id,
                    node_name="late",
                    model_name="synthetic",
                    prompt_tokens=5,
                )
            )
            await writer.commit()
        async with AsyncSession(async_engine) as reader:
            snapshot = await DebugHistoryRepository(reader).read_run(target, admission.run_id)
            assert snapshot.calls.total == 2
            count = await reader.scalar(
                select(func.count())
                .select_from(TokenUsageLog)
                .where(TokenUsageLog.run_id == admission.run_id)
            )
            assert count == 2 and not reader.new and not reader.dirty


async def test_exact_total_and_declared_cut_ignore_rolled_back_calls(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    (target,) = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    async with admitted_runtime(async_engine, target) as admission:
        async with AsyncSession(async_engine) as writer:
            writer.add_all(
                [
                    TokenUsageLog(
                        user_id=target.owner_id,
                        run_id=admission.run_id,
                        node_name="repeated",
                        model_name="synthetic",
                        prompt_tokens=1,
                    )
                    for _ in range(DEBUG_OBSERVATION_HISTORY_ROWS + 3)
                ]
            )
            await writer.commit()
            writer.add(
                TokenUsageLog(
                    user_id=target.owner_id,
                    run_id=admission.run_id,
                    node_name="rolled_back",
                    model_name="synthetic",
                )
            )
            await writer.flush()
            await writer.rollback()
        async with AsyncSession(async_engine) as reader:
            result = await DebugHistoryRepository(reader).read_run(target, admission.run_id)
            assert result.calls.total == DEBUG_OBSERVATION_HISTORY_ROWS + 3
            assert len(result.calls.rows) == DEBUG_OBSERVATION_HISTORY_ROWS
            assert result.calls.truncated
            assert {row["node_name"] for row in result.calls.rows} == {"repeated"}
            identities = [(row["created_at"], row["id"]) for row in result.calls.rows]
            assert identities == sorted(identities)
            assert result.billing is None
