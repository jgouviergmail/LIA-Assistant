"""Atomic source withdrawal; no network, notifications or capacity release."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.conversations.live_models import LiveReservation
from src.domains.shared.training_lifecycle import install_training_lifecycle
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.execution_store import revoke_executions
from src.domains.training.live_ownership import revoke_live
from src.domains.training.mail_models import TrainingMailHandoff
from src.domains.training.mail_withdrawal import erase_mail_payloads
from src.domains.training.models import TrainingAttempt
from src.domains.training.repository import database_now
from src.domains.training.withdrawal import withdraw
from src.domains.workboard.models import WorkboardTicket


class NativeTrainingLifecycle:
    """Sensitive payloads disappear while independent command receipts remain."""

    async def account(self, db: AsyncSession, owner: UUID) -> None:
        """Include a peer's copy of a source owned or held by the departing account."""
        await erase_mail_payloads(db, TrainingMailHandoff.user_id == owner)
        await revoke_executions(db, TrainingExecution.user_id == owner, await database_now(db))
        await revoke_live(db, LiveReservation.user_id == owner, await database_now(db))
        sources = select(WorkboardTicket.id).where(
            or_(WorkboardTicket.owner_user_id == owner, WorkboardTicket.assignee_user_id == owner)
        )
        await withdraw(
            db, or_(TrainingAttempt.user_id == owner, TrainingAttempt.source_ticket_id.in_(sources))
        )

    async def source(self, db: AsyncSession, ticket: UUID) -> None:
        """Root deletion also revokes copies of children before FK actions run."""
        sources = (
            select(WorkboardTicket.id)
            .where(WorkboardTicket.id == ticket)
            .cte("training_source_tree", recursive=True)
        )
        sources = sources.union_all(
            select(WorkboardTicket.id).join(sources, WorkboardTicket.parent_id == sources.c.id)
        )
        await withdraw(db, TrainingAttempt.source_ticket_id.in_(select(sources.c.id)))


install_training_lifecycle(NativeTrainingLifecycle())
