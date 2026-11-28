"""Erase imported words without erasing an already claimed native draft submission."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.domains.training.mail_models import HandoffSource, TrainingMailHandoff, TrainingMailPayload


async def withdraw_mail(db: AsyncSession, kind: HandoffSource, source: UUID) -> None:
    """Withdraw every unadopted copy of a changed/deleted source in the same transaction."""
    await erase_mail_payloads(
        db, (TrainingMailHandoff.source_kind == kind) & (TrainingMailHandoff.source_id == source)
    )


async def erase_mail_payloads(db: AsyncSession, predicate: ColumnElement[bool]) -> None:
    """Preserve durable pending/unknown submission identities across content erasure."""
    identities = select(TrainingMailHandoff.id).where(predicate)
    await db.execute(delete(TrainingMailPayload).where(TrainingMailPayload.id.in_(identities)))
