"""Bounded content-free command receipts in the same transaction as their effect."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_RECEIPT_SECONDS
from src.domains.training.errors import refuse
from src.domains.training.models import TrainingCommandReceipt
from src.domains.training.schemas import CommandResult
from src.domains.training.types import TrainingFeature

#: Operations whose receipt names the model execution they admitted.
PRODUCER_OPERATIONS = frozenset(
    {"actor", "prepare", "help", "feedback", "research_before", "research_during"}
)


async def replay(db: AsyncSession, owner: UUID, command: UUID, digest: str) -> CommandResult | None:
    """Read an acknowledged identity, never a cached private result body."""
    row = await db.scalar(
        select(TrainingCommandReceipt).where(
            TrainingCommandReceipt.user_id == owner, TrainingCommandReceipt.command_id == command
        )
    )
    if row is None:
        return None
    if row.digest != digest:
        refuse("training_command_conflict")
    return CommandResult(
        command_id=command,
        resource_id=row.resource_id,
        revision=row.result_revision,
        replayed=True,
        execution_id=(row.result_id if row.operation in PRODUCER_OPERATIONS else None),
        checkpoint_id=row.result_id if row.operation == "checkpoint" else None,
    )


async def check_creation_budget(
    db: AsyncSession, owner: UUID, now: datetime, feature: TrainingFeature, allowance: int
) -> None:
    """Deleting a preparation never replenishes its rolling creation allowance.

    Each feature counts its own creations: practising a language never spends
    the Theatre's allowance, nor the reverse.
    """
    count = await db.scalar(
        select(func.count())
        .select_from(TrainingCommandReceipt)
        .where(
            TrainingCommandReceipt.user_id == owner,
            TrainingCommandReceipt.operation == "create",
            TrainingCommandReceipt.feature == feature,
            TrainingCommandReceipt.created_at > now - timedelta(days=1),
        )
    )
    if (count or 0) >= allowance:
        refuse("training_creation_limit", 429)


async def record(
    db: AsyncSession,
    owner: UUID,
    command: UUID,
    resource: UUID,
    operation: str,
    digest: str,
    revision: int,
    now: datetime,
    result_id: UUID | None = None,
    *,
    feature: TrainingFeature | None = None,
) -> CommandResult:
    """Flush the receipt with its effect so neither can commit alone.

    A creation names its feature, whose daily allowance it counts against.
    """
    db.add(
        TrainingCommandReceipt(
            user_id=owner,
            command_id=command,
            resource_id=resource,
            operation=operation,
            feature=feature,
            digest=digest,
            result_revision=revision,
            result_id=result_id,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(seconds=TRAINING_RECEIPT_SECONDS),
        )
    )
    await db.flush()
    return CommandResult(
        command_id=command,
        resource_id=resource,
        revision=revision,
        replayed=False,
        execution_id=(result_id if operation in PRODUCER_OPERATIONS else None),
        checkpoint_id=result_id if operation == "checkpoint" else None,
    )
