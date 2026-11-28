"""Withdraw private derivatives before a native ticket mutation commits."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.shared.focus_lifecycle import focus_lifecycle
from src.domains.shared.training_lifecycle import training_lifecycle


async def withdraw_source(db: AsyncSession, ticket: UUID) -> None:
    """Join every registered consumer's withdrawal to the caller's source fence."""
    await focus_lifecycle().source(db, ticket)
    await training_lifecycle().source(db, ticket)
