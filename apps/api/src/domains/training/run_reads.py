"""Read execution facts and the native recovered bill without replaying any work."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.training.commands import PRODUCER_OPERATIONS
from src.domains.training.errors import refuse
from src.domains.training.execution_store import owned_execution
from src.domains.training.models import TrainingCommandReceipt
from src.domains.training.run_schemas import RunView
from src.domains.training.usage import read_run_usage


async def read_run(db: AsyncSession, owner: UUID, identity: UUID) -> RunView:
    """The native usage batch recovery can settle the bill without a second provider call."""
    row = await owned_execution(db, owner, identity)
    usage = await read_run_usage(db, owner, identity)
    return RunView(
        id=row.id,
        attempt_id=row.attempt_id,
        phase=row.phase,
        outcome=row.outcome,
        failure_code=row.failure_code,
        revoked=row.revoked_at is not None,
        usage_state=usage.usage_state,
        cost_eur=usage.cost_eur,
        decision_available=row.decision_available,
    )


async def recover_command(db: AsyncSession, owner: UUID, command: UUID) -> RunView:
    """Resolve uncertain submission from its committed receipt; absence cannot start work."""
    receipt = await db.scalar(
        select(TrainingCommandReceipt).where(
            TrainingCommandReceipt.user_id == owner, TrainingCommandReceipt.command_id == command
        )
    )
    if receipt is None or receipt.result_id is None or receipt.operation not in PRODUCER_OPERATIONS:
        refuse("training_execution_unavailable", 404)
    return await read_run(db, owner, receipt.result_id)
