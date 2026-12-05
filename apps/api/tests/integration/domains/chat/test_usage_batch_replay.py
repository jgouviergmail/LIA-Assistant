"""Native ledger ingestion survives lost acknowledgments and caller transaction rollback."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.batch_repository import UsageBatchConflict, UsageBatchRepository
from src.domains.chat.models import MessageTokenSummary, TokenUsageLog, UserStatistics
from src.domains.chat.repository import UserStatisticsRepository
from src.domains.chat.run_records import _run_google_api_records
from src.domains.chat.service import TrackingContext
from src.domains.chat.tracking_persistence import freeze_usage
from src.domains.chat.tracking_records import (
    GoogleApiRecord,
    ImageGenerationRecord,
    TokenUsageRecord,
    TTSUsageRecord,
)
from src.domains.usage_limits.models import InstanceDailyBudget
from src.infrastructure.scheduler.usage_batch_recovery import recover_usage_batch
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


def _tracker(owner: UUID) -> TrackingContext:
    tracker = TrackingContext(str(uuid4()), owner, "test_usage_batch", None, auto_commit=False)
    tracker._node_records.append(
        TokenUsageRecord("focus_coach", "fixture-model", 11, 7, 0, 0.04, 0.03, Decimal("0.75"))
    )
    return tracker


async def _counts(db: AsyncSession, tracker: TrackingContext) -> tuple[int, int, int]:
    logs = await db.scalar(
        select(func.count())
        .select_from(TokenUsageLog)
        .where(TokenUsageLog.run_id == tracker.run_id)
    )
    summary = await db.scalar(
        select(MessageTokenSummary.total_prompt_tokens).where(
            MessageTokenSummary.run_id == tracker.run_id
        )
    )
    stats = await db.scalar(
        select(UserStatistics.total_prompt_tokens).where(UserStatistics.user_id == tracker.user_id)
    )
    return int(logs or 0), int(summary or 0), int(stats or 0)


async def test_committed_usage_with_lost_ack_is_not_added_twice(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    tracker = _tracker(owner)

    class LostAckSession(AsyncSession):
        lost = False

        async def commit(self) -> None:
            await super().commit()
            async with AsyncSession(async_engine) as observer:
                landed = (await _counts(observer, tracker))[0] > 0
            if landed and not self.lost:
                self.lost = True
                raise ConnectionError("simulated lost commit acknowledgment")

    try:
        async with LostAckSession(async_engine, expire_on_commit=False) as db:
            with pytest.raises(ConnectionError):
                await tracker._do_persist(db, commit=True)
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            await tracker._do_persist(db, commit=True)
            assert await _counts(db, tracker) == (1, 11, 11)
    finally:
        TrackingContext.cleanup_run_records(tracker.run_id)


async def test_external_rollback_preserves_received_usage_for_retry(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    tracker = _tracker(owner)
    try:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            await tracker._do_persist(db, commit=False)
            await db.rollback()
            assert tracker.pending_families()["llm"] == 1
            # A later unrelated transaction is not the discarded batch's acknowledgment.
            await db.execute(select(1))
            await db.commit()
            assert tracker.pending_families()["llm"] == 1
            await tracker._do_persist(db, commit=False)
            await db.commit()
            assert tracker.pending_families()["llm"] == 0
            assert await _counts(db, tracker) == (1, 11, 11)
    finally:
        TrackingContext.cleanup_run_records(tracker.run_id)


async def test_multimodal_batch_failure_rolls_back_all_ledgers_then_recovers_once(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    tracker = _tracker(owner)
    tracker._google_api_records.append(
        GoogleApiRecord(
            "places", "search", Decimal("0.04"), Decimal("0.03"), Decimal("0.75"), units=3
        )
    )
    tracker._image_generation_records.append(
        ImageGenerationRecord(
            "image-fixture",
            "standard",
            "1024x1024",
            1,
            Decimal("0.4"),
            Decimal("0.3"),
            Decimal("0.75"),
            "never retained private prompt",
        )
    )
    tracker._tts_records.append(
        TTSUsageRecord(
            "fixture", "speech-fixture", 200, Decimal("0.04"), Decimal("0.03"), Decimal("0.75")
        )
    )
    tracker._message_count = 1
    batch = freeze_usage(tracker)
    assert "never retained private prompt" not in batch.model_dump_json()
    async with AsyncSession(async_engine) as db:
        before = await db.scalar(
            select(InstanceDailyBudget.spent_cost_eur).where(
                InstanceDailyBudget.utc_day == batch.received_at.date()
            )
        ) or Decimal(0)

    async def fail_stats(db: AsyncSession, summary: dict[str, int | float]) -> None:
        raise RuntimeError("injected last ledger failure")

    monkeypatch.setattr(tracker, "_update_user_statistics", fail_stats)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        with pytest.raises(RuntimeError, match="last ledger"):
            await tracker._do_persist(db, commit=True)
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        assert await _counts(db, tracker) == (0, 0, 0)
        persisted = await db.get(UsagePersistenceBatch, batch.id)
        assert persisted is not None and persisted.applied_at is None
        assert (
            await db.scalar(
                select(InstanceDailyBudget.spent_cost_eur).where(
                    InstanceDailyBudget.utc_day == batch.received_at.date()
                )
            )
            or Decimal(0)
        ) == before

    @asynccontextmanager
    async def test_db() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    monkeypatch.setattr("src.infrastructure.scheduler.usage_batch_recovery.get_db_context", test_db)
    monkeypatch.setattr("src.domains.chat.service.get_db_context", test_db)
    live_record = batch.google[0]
    _run_google_api_records[tracker.run_id] = [live_record]
    try:
        assert all(
            await asyncio.gather(recover_usage_batch(batch.id), recover_usage_batch(batch.id))
        )
        assert _run_google_api_records[tracker.run_id] == [live_record]
        async with AsyncSession(async_engine) as db:
            assert await _counts(db, tracker) == (1, 11, 11)
            summary = await db.scalar(
                select(MessageTokenSummary).where(MessageTokenSummary.run_id == tracker.run_id)
            )
            stats = await db.scalar(select(UserStatistics).where(UserStatistics.user_id == owner))
            assert summary is not None and stats is not None
            assert summary.google_api_requests == 3 and summary.image_generation_requests == 1
            assert summary.tts_cost_eur == Decimal("0.03")
            assert stats.total_cost_eur == Decimal("0.06")  # Native LLM + TTS column.
            assert stats.total_google_api_cost_eur == Decimal("0.03")
            assert stats.total_image_generation_cost_eur == Decimal("0.3")
            assert summary.billed_cost_eur == Decimal("0.39")
            after = await db.scalar(
                select(InstanceDailyBudget.spent_cost_eur).where(
                    InstanceDailyBudget.utc_day == batch.received_at.date()
                )
            )
            assert after - before == Decimal("0.39")
    finally:
        TrackingContext.cleanup_run_records(tracker.run_id)


async def test_one_batch_identity_cannot_name_changed_usage(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    tracker = _tracker(owner)
    batch = freeze_usage(tracker)
    async with AsyncSession(async_engine) as db:
        await UsageBatchRepository(db).accept(batch)
        await db.commit()
        with pytest.raises(UsageBatchConflict):
            await UsageBatchRepository(db).accept(batch.model_copy(update={"messages": 2}))
    TrackingContext.cleanup_run_records(tracker.run_id)


async def test_parallel_native_model_and_speech_statistics_never_lose_either_cost(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    cycle = datetime.now(UTC) - timedelta(days=1)
    async with AsyncSession(async_engine) as db:
        db.add(UserStatistics(user_id=owner, current_cycle_start=cycle))
        await db.commit()
    original = UserStatisticsRepository.get_by_user_id
    both_read = asyncio.Event()
    readers = 0

    async def synchronize_legacy_read(
        repo: UserStatisticsRepository, user_id: UUID
    ) -> UserStatistics | None:
        nonlocal readers
        row = await original(repo, user_id)
        readers += 1
        if readers == 2:
            both_read.set()
        await asyncio.wait_for(both_read.wait(), timeout=2)
        return row

    monkeypatch.setattr(UserStatisticsRepository, "get_by_user_id", synchronize_legacy_read)

    async def model() -> None:
        async with AsyncSession(async_engine) as db:
            await UserStatisticsRepository(db).create_or_update(
                owner,
                cycle,
                {
                    "tokens_in": 11,
                    "tokens_out": 7,
                    "tokens_cache": 0,
                    "cost_eur": 0.03,
                    "message_count": 1,
                },
            )
            await db.commit()

    async def speech() -> None:
        async with AsyncSession(async_engine) as db:
            await UserStatisticsRepository(db).add_stt_usage(owner, 20, Decimal("0.04"), cycle)
            await db.commit()

    await asyncio.gather(model(), speech())
    async with AsyncSession(async_engine) as db:
        stats = await db.scalar(select(UserStatistics).where(UserStatistics.user_id == owner))
        assert stats is not None
        assert stats.total_prompt_tokens == 11 and stats.total_stt_audio_seconds == 20
        assert stats.total_cost_eur == stats.cycle_cost_eur == Decimal("0.07")
