"""Repetition costs read native billing once, including failures and recovery."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.models import MessageTokenSummary
from src.domains.training.execution_models import TrainingExecution, UsageState
from src.domains.training.usage import read_attempt_usage

pytestmark = pytest.mark.integration


async def test_attempt_totals_preserve_partial_bill_and_recover_without_double_counting(
    db_session: AsyncSession,
) -> None:
    owner, stranger, attempt, other_attempt = uuid4(), uuid4(), uuid4(), uuid4()
    # Summaries have no account FK; these facts-only rows live in the rollback fixture.
    now = datetime.now(UTC)

    def execution(target: UUID, state: UsageState, *, user: UUID = owner) -> TrainingExecution:
        return TrainingExecution(
            user_id=user,
            attempt_id=target,
            run_id=str(uuid4()),
            owner_token=uuid4(),
            worker_boot_id=uuid4(),
            revision=1,
            capability_revision=1,
            feature="theatre",
            purpose="actor",
            phase="closed",
            outcome="failed",
            closed_at=now,
            usage_state=state,
        )

    paid = execution(attempt, "available")
    recovering = execution(attempt, "pending")
    unknown = execution(attempt, "unavailable")
    not_sent = execution(attempt, "not_sent")
    elsewhere = execution(other_attempt, "available")
    foreign = execution(attempt, "available", user=stranger)
    db_session.add_all([paid, recovering, unknown, not_sent, elsewhere, foreign])
    for row in (paid, recovering, elsewhere, foreign):
        db_session.add(
            MessageTokenSummary(
                user_id=row.user_id,
                run_id=row.run_id,
                session_id=row.run_id,
                total_prompt_tokens=100,
                total_completion_tokens=20,
                total_cached_tokens=40,
                total_cost_eur=Decimal("0.001234"),
                tts_cost_eur=Decimal("0.000006"),
            )
        )
    pending = UsagePersistenceBatch(
        user_id=owner,
        run_id=recovering.run_id,
        digest="a" * 64,
        envelope="{}",
    )
    db_session.add(pending)
    await db_session.flush()
    totals = (await read_attempt_usage(db_session, owner, [attempt]))[attempt]
    assert totals.recorded_runs == 2
    assert totals.pending_runs == 1 and totals.unavailable_runs == 1
    assert totals.prompt_tokens == 200 and totals.completion_tokens == 40
    assert totals.cached_tokens == 80  # A subset of input, never added to the total again.
    assert totals.cost_eur == Decimal("0.002480")
    pending.applied_at = now
    await db_session.flush()
    recovered = (await read_attempt_usage(db_session, owner, [attempt]))[attempt]
    assert recovered.pending_runs == 0 and recovered.unavailable_runs == 1
    assert recovered.cost_eur == totals.cost_eur
    assert recovered.prompt_tokens == totals.prompt_tokens
    empty = uuid4()
    assert (await read_attempt_usage(db_session, owner, [empty]))[empty].cost_eur == 0
    assert await read_attempt_usage(db_session, owner, []) == {}
