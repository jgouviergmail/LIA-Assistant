"""Withdraw roots and every dependent transient branch under native source/account fences."""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.domains.conversations.live_models import LiveReservation
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.execution_store import revoke_executions
from src.domains.training.lineage import dependents
from src.domains.training.live_ownership import revoke_live
from src.domains.training.mail_withdrawal import withdraw_mail
from src.domains.training.models import TrainingAttempt, TrainingPayload
from src.domains.training.repository import database_now
from src.infrastructure.account_exports import get_account_exports


async def withdraw(db: AsyncSession, predicate: ColumnElement[bool]) -> None:
    """Erase words, revoke producers and archives; never pretend a producer has joined.

    A withdrawn rehearsal has no words left to keep: it lapses at once, whatever
    deadline it had — a kept one has none, and would otherwise stay for ever as a
    row nobody can read, holding the account's one active rehearsal.
    """
    identities = dependents(predicate)
    now = await database_now(db)
    await revoke_executions(db, TrainingExecution.attempt_id.in_(identities), now)
    await revoke_live(db, LiveReservation.attempt_id.in_(identities), now)
    rows = (
        await db.scalars(
            select(TrainingAttempt)
            .where(TrainingAttempt.id.in_(identities))
            .order_by(TrainingAttempt.id)
            .with_for_update()
        )
    ).all()
    for row in rows:
        await withdraw_mail(db, "attempt", row.id)
        await db.execute(delete(TrainingPayload).where(TrainingPayload.id == row.id))
        row.expires_at = min(row.expires_at, now)
        row.revision += 1
    for owner in sorted({row.user_id for row in rows}):
        await get_account_exports().invalidate(db, owner)
