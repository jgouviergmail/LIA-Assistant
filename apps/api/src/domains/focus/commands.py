"""Bounded content-free receipts; replay never reuses a cached private response."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import FOCUS_RECEIPT_SECONDS
from src.domains.focus.errors import refuse
from src.domains.focus.models import FocusCommandReceipt
from src.domains.focus.schemas import CommandResult


def receipt_result(row: FocusCommandReceipt, *, replayed: bool) -> CommandResult:
    """Expose only committed identities and revisions."""
    return CommandResult(
        command_id=row.command_id,
        resource_id=row.resource_id,
        result_id=row.result_id,
        revision=row.result_revision,
        replayed=replayed,
    )


async def replay(db: AsyncSession, owner: UUID, command: UUID, digest: str) -> CommandResult | None:
    """An identical command returns its receipt before any grant/source reacquisition."""
    row = await db.scalar(
        select(FocusCommandReceipt).where(
            FocusCommandReceipt.user_id == owner,
            FocusCommandReceipt.command_id == command,
        )
    )
    if row is None:
        return None
    if row.digest != digest:
        refuse("focus_command_conflict")
    return receipt_result(row, replayed=True)


async def check_creation_budget(db: AsyncSession, owner: UUID, now: datetime) -> None:
    """Deleted resources cannot reset a rolling account creation budget."""
    count = await db.scalar(
        select(func.count())
        .select_from(FocusCommandReceipt)
        .where(
            FocusCommandReceipt.user_id == owner,
            FocusCommandReceipt.operation.in_(("create", "rhythm_create")),
            FocusCommandReceipt.issued_at > now - timedelta(days=1),
        )
    )
    if (count or 0) >= settings.focus_creations_per_day:
        refuse("focus_creation_limit", 429)


def record(
    db: AsyncSession,
    owner: UUID,
    command: UUID,
    operation: str,
    resource: UUID,
    digest: str,
    revision: int,
    result: UUID,
    now: datetime,
    nonce: UUID | None = None,
) -> CommandResult:
    """Stage one receipt in the same transaction as its effect."""
    row = FocusCommandReceipt(
        user_id=owner,
        command_id=command,
        operation=operation,
        resource_id=resource,
        digest=digest,
        result_revision=revision,
        result_id=result,
        grant_nonce=nonce,
        issued_at=now,
        expires_at=now + timedelta(seconds=FOCUS_RECEIPT_SECONDS),
    )
    db.add(row)
    return receipt_result(row, replayed=False)
