"""Real PostgreSQL persistence, monotonic concurrency and personal billing isolation."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import TRAINING_LIVE_TOKEN_MAX
from src.core.conversation_execution import ExecutionPhase
from src.core.exceptions import BaseAPIException
from src.domains.chat.models import MessageTokenSummary
from src.domains.conversations.live_models import LiveReservation
from src.domains.live.schemas import LiveRates, LiveVendorBill
from src.domains.training.live_schemas import TrainingLiveStatus
from src.domains.training.live_usage import owned_usage, record_observation
from src.domains.training.live_usage_closing import with_personal_usage
from src.domains.training.live_usage_models import TrainingLiveUsage
from src.domains.training.live_usage_schemas import LiveUsageObservation
from src.domains.training.usage import read_attempt_usage
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


def observed(tokens: int, seconds: int) -> LiveUsageObservation:
    """A native cumulative text-only report."""
    return LiveUsageObservation(
        reports=1, text_in=tokens, audio_in=0, text_out=0, audio_out=0, thoughts=0, seconds=seconds
    )


async def seed(engine: AsyncEngine, owner: UUID, attempt: UUID, *, vendor: bool = False) -> UUID:
    """Commit one opened connection with server-owned tariffs and conversion."""
    identity = uuid4()
    rates = LiveRates(
        pricing_unit="per_1m_tokens", input_unit_price=2, output_unit_price=4, usd_eur_rate=0.9
    )
    async with AsyncSession(engine) as db:
        db.add(
            TrainingLiveUsage(
                id=identity,
                user_id=owner,
                attempt_id=attempt,
                generation=1,
                provider="elevenlabs" if vendor else "gemini",
                model="isolated-agent" if vendor else "voice-model",
                usd_eur_rate=Decimal(".9"),
                rates=None if vendor else rates.model_dump(mode="json"),
            )
        )
        await db.commit()
    return identity


async def test_cumulative_retries_concurrent_frames_and_new_visit(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """A second session sees each connection once; late frames cannot undo the final close."""
    owner = await commit_owner(async_engine, committed_user_ids)
    attempt, other = uuid4(), uuid4()
    first = await seed(async_engine, owner, attempt)
    second = await seed(async_engine, owner, attempt)
    await seed(async_engine, owner, other)

    async def report(identity: UUID, tokens: int, seconds: int, *, final: bool = False) -> None:
        async with AsyncSession(async_engine) as db:
            await record_observation(
                db, owner, identity, 1, observed(tokens, seconds), finalized=final
            )
            await db.commit()

    await asyncio.gather(report(first, 100, 30), report(first, 40, 10), report(first, 100, 30))
    await report(first, 150, 45, final=True)
    await report(first, 200, 80)  # A stale publisher after closure owns no further figures.
    await report(second, 50, 15, final=True)
    async with AsyncSession(async_engine) as db:
        values = (await read_attempt_usage(db, owner, [attempt]))[attempt]
        assert len(values.personal_live) == 2
        assert sum(row.tokens or 0 for row in values.personal_live) == 200
        assert sum(row.cost_eur or 0 for row in values.personal_live) == Decimal(".00036")
        assert sum(row.seconds for row in values.personal_live) == 60
        assert all(row.finalized for row in values.personal_live)
        assert values.cost_eur == 0 and values.prompt_tokens == 0 and values.recorded_runs == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(MessageTokenSummary)
                .where(MessageTokenSummary.user_id == owner)
            )
            == 0
        )
        assert await owned_usage(db, uuid4(), first) is None
        with pytest.raises(BaseAPIException):
            await record_observation(db, owner, first, 2, observed(1000, 90))


async def test_rollback_leaves_last_observation_intact(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    """A crash before commit neither settles nor loses the previous readout."""
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await seed(async_engine, owner, uuid4())
    async with AsyncSession(async_engine) as db:
        await record_observation(db, owner, identity, 1, observed(50, 10))
        await db.commit()
        await record_observation(db, owner, identity, 1, observed(100, 20), finalized=True)
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        row = await owned_usage(db, owner, identity)
        assert row is not None and row.tokens == 50 and not row.finalized


async def test_unstorable_cost_refuses_without_poisoning_or_finalizing_the_last_meter(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """Bad browser counters never cause a SQL error or prevent a later bare close."""
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await seed(async_engine, owner, uuid4())
    async with AsyncSession(async_engine) as db:
        await record_observation(db, owner, identity, 1, observed(50, 10))
        await db.commit()
        with pytest.raises(BaseAPIException) as refused:
            await record_observation(db, owner, identity, 1, observed(10**16, 30), finalized=True)
        assert refused.value.status_code == 422
        # No rollback is needed: admission refused before mutating the ORM or flushing.
        row = await record_observation(db, owner, identity, 1, None, finalized=True)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        row = await owned_usage(db, owner, identity)
        assert row is not None and row.tokens == 50 and row.seconds == 10 and row.finalized


async def test_monotonic_merge_cannot_overflow_the_persisted_token_total(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """Two individually valid frames cannot combine into an invalid SQL total."""
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await seed(async_engine, owner, uuid4())
    half = TRAINING_LIVE_TOKEN_MAX // 2 + 1
    async with AsyncSession(async_engine) as db:
        row = await owned_usage(db, owner, identity)
        assert row is not None
        row.rates = LiveRates(
            pricing_unit="per_1m_tokens", input_unit_price=0, output_unit_price=0, usd_eur_rate=1
        ).model_dump(mode="json")
        await record_observation(db, owner, identity, 1, observed(half, 10))
        await db.commit()
        second = observed(0, 20).model_copy(update={"text_out": half})
        with pytest.raises(BaseAPIException) as refused:
            await record_observation(db, owner, identity, 1, second, finalized=True)
        assert refused.value.status_code == 422
        row = await record_observation(db, owner, identity, 1, None, finalized=True)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        row = await owned_usage(db, owner, identity)
        assert row is not None and row.tokens == half and row.seconds == 10 and row.finalized


async def test_legacy_connection_stays_unknown_beside_a_new_recorded_connection(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """No old session is invented as free, nor hidden when a newer generation has figures."""
    owner = await commit_owner(async_engine, committed_user_ids)
    attempt, legacy = uuid4(), uuid4()
    async with AsyncSession(async_engine) as db:
        db.add(
            LiveReservation(
                user_id=owner,
                feature="theatre",
                attempt_id=attempt,
                attempt_revision=1,
                generation=1,
                capability_revision=1,
                live_capability_revision=1,
                worker_id=uuid4(),
                run_id=str(uuid4()),
                stream_id=legacy.hex,
                phase=ExecutionPhase.CLOSED,
                closed_at=datetime.now(UTC),
            )
        )
        await db.commit()
    current = await seed(async_engine, owner, attempt)
    async with AsyncSession(async_engine) as db:
        row = await owned_usage(db, owner, current)
        assert row is not None
        row.generation = 2
        await db.flush()
        await record_observation(db, owner, current, 2, observed(100, 30), finalized=True)
        await db.commit()
    async with AsyncSession(async_engine) as db:
        values = (await read_attempt_usage(db, owner, [attempt]))[attempt].personal_live
        assert len(values) == 2
        old = next(value for value in values if value.session_id == legacy)
        new = next(value for value in values if value.session_id == current)
        assert old.tokens is None and old.cost_eur is None and old.finalized
        assert new.tokens == 100 and new.cost_eur == Decimal(".00018")


async def test_vendor_bill_survives_cache_release_and_lost_close_response(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Recovery uses durable coordinates, and never asks the vendor again after a saved bill."""
    owner = await commit_owner(async_engine, committed_user_ids)
    attempt = uuid4()
    identity = await seed(async_engine, owner, attempt, vendor=True)
    async with AsyncSession(async_engine) as db:
        await record_observation(
            db,
            owner,
            identity,
            1,
            observed(0, 20),
            finalized=True,
            conversation_id="provider-conversation",
        )
        user = await db.get(User, owner)
        assert user is not None
        db.expunge(user)
        await db.commit()
    calls = 0

    @asynccontextmanager
    async def context() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine) as db:
            yield db
            await db.commit()

    async def vendor(*args: object, **kwargs: object) -> LiveVendorBill:
        nonlocal calls
        calls += 1
        assert args[2:] == ("elevenlabs", ["provider-conversation"])
        assert kwargs == {"expected_model": "isolated-agent"}
        return LiveVendorBill(provider="elevenlabs", cost_usd=0.2, duration_seconds=22)

    monkeypatch.setattr("src.domains.training.live_usage_closing.get_db_context", context)
    monkeypatch.setattr("src.domains.training.live_usage_closing.fetch_provider_bill", vendor)
    status = TrainingLiveStatus(
        session_id=identity,
        attempt_id=attempt,
        generation=1,
        phase=ExecutionPhase.CLOSED,
        revoked=True,
        closed_at=None,
    )
    first = await with_personal_usage(user, status)
    second = await with_personal_usage(
        user, status.model_copy(update={"vendor_bill": None, "personal_usage": None})
    )
    assert calls == 1 and first.personal_usage == second.personal_usage
    assert second.personal_usage is not None and second.personal_usage.cost_eur == Decimal(".18")
    assert second.personal_usage.tokens is None and second.personal_usage.seconds == 22
