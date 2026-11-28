"""Read native bills by repetition without replay, inherited cost or duplicate cache tokens."""

from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.models import MessageTokenSummary
from src.domains.training.execution_models import TrainingExecution, UsageState
from src.domains.training.live_usage import read_personal_usage
from src.domains.training.usage_schemas import AttemptUsage


class RunUsage(BaseModel):
    """One run uses the same completion predicate as its repetition."""

    usage_state: UsageState = Field(description="Native bill availability")
    cost_eur: Decimal | None = Field(description="Full bill only after native usage is settled")


def _usage_state() -> ColumnElement[str]:
    """A summary is complete only after work and every pending native batch have settled."""
    pending = (
        select(UsagePersistenceBatch.id)
        .where(
            UsagePersistenceBatch.user_id == TrainingExecution.user_id,
            UsagePersistenceBatch.run_id == TrainingExecution.run_id,
            UsagePersistenceBatch.applied_at.is_(None),
        )
        .correlate(TrainingExecution)
        .exists()
    )
    return case(
        (TrainingExecution.usage_state == "not_sent", "not_sent"),
        (TrainingExecution.usage_state == "unavailable", "unavailable"),
        (TrainingExecution.closed_at.is_(None) | pending, "pending"),
        (MessageTokenSummary.id.is_not(None), "available"),
        (TrainingExecution.usage_state == "available", "unavailable"),
        else_="pending",
    )


async def read_run_usage(db: AsyncSession, owner: UUID, identity: UUID) -> RunUsage:
    """Read one owned execution's current native accounting facts."""
    state = _usage_state()
    row = (
        await db.execute(
            select(
                state.label("usage_state"),
                case(
                    (state == "available", MessageTokenSummary.billed_cost_sql()), else_=None
                ).label("cost_eur"),
            )
            .select_from(TrainingExecution)
            .outerjoin(
                MessageTokenSummary,
                (MessageTokenSummary.run_id == TrainingExecution.run_id)
                & (MessageTokenSummary.user_id == owner),
            )
            .where(TrainingExecution.user_id == owner, TrainingExecution.id == identity)
        )
    ).one()
    return RunUsage.model_validate(row._mapping)


async def read_attempt_usage(
    db: AsyncSession, owner: UUID, identities: Sequence[UUID]
) -> dict[UUID, AttemptUsage]:
    """Aggregate exactly each requested repetition, including failed/revoked paid runs.

    Args:
        db: The caller's short read session.
        owner: Authenticated account owning the executions and native bills.
        identities: Already authorized repetition identities, usually one history page.

    Returns:
        Recorded subtotals and unresolved-run counts; a repetition with no run is zero.
    """
    totals = {identity: AttemptUsage() for identity in identities}
    if not totals:
        return totals
    state = _usage_state()
    recorded = MessageTokenSummary.id.is_not(None) & (state != "not_sent")
    rows = await db.execute(
        select(
            TrainingExecution.attempt_id,
            func.count(MessageTokenSummary.id).filter(recorded).label("recorded_runs"),
            func.count().filter(state == "pending").label("pending_runs"),
            func.count().filter(state == "unavailable").label("unavailable_runs"),
            func.coalesce(
                func.sum(MessageTokenSummary.total_prompt_tokens).filter(recorded), 0
            ).label("prompt_tokens"),
            func.coalesce(
                func.sum(MessageTokenSummary.total_completion_tokens).filter(recorded), 0
            ).label("completion_tokens"),
            func.coalesce(
                func.sum(MessageTokenSummary.total_cached_tokens).filter(recorded), 0
            ).label("cached_tokens"),
            func.coalesce(
                func.sum(MessageTokenSummary.billed_cost_sql()).filter(recorded), 0
            ).label("cost_eur"),
        )
        .select_from(TrainingExecution)
        .outerjoin(
            MessageTokenSummary,
            (MessageTokenSummary.run_id == TrainingExecution.run_id)
            & (MessageTokenSummary.user_id == owner),
        )
        .where(TrainingExecution.user_id == owner, TrainingExecution.attempt_id.in_(identities))
        .group_by(TrainingExecution.attempt_id)
    )
    for row in rows:
        totals[row.attempt_id] = AttemptUsage.model_validate(row._mapping)
    for identity, connections in (await read_personal_usage(db, owner, identities)).items():
        totals[identity].personal_live = connections
    return totals
