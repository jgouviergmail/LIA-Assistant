"""Closing coaching executions whose producer never joined; this module has no provider call path.

Two attestations close them — never an age, a lease or a lost client. An operator's, for
an exact stopped boot (:func:`close_stopped_worker`); and the server's, once the boot of
an attested execution lost its liveness session (:func:`release_dead_producers`, ADR-378
amendment 2026-12-04). Both run the same transition: the slot is freed, the payload
erased, and a dispatched call stays « unknown », never replayed. A freed execution
refuses its former owner's dispatch, publication and close (``attempts.FocusAttempts``),
so a boot that outlived its session interrupts its coaching and corrupts nothing.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.core.config import settings
from src.core.orphan_work import OrphanWork
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.repository import database_now
from src.infrastructure.account_exports import get_account_exports
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import (
    dead_boots,
    note_orphan_work_recovered,
    recover_or_leave,
)


async def close_stopped_worker(db: AsyncSession, worker: UUID, attested: UUID) -> int:
    """Close only an explicitly attested boot; age, lease and client loss prove nothing."""
    if worker != attested:
        raise ValueError("focus_worker_stop_attestation_required")
    rows = await _unclosed(db, FocusExecution.worker_boot_id == worker)
    await _close_unjoined(db, rows, by_operator=True)
    return len(rows)


async def release_dead_producers(owner: UUID) -> int:
    """Free the coaching slots dead workers left in this request's way, before it reserves.

    In the way: the account's own unclosed execution (one per account), and — when the
    instance holds ``focus_producers_max`` of them — every unclosed execution. Only
    executions the server attested at their reservation, of boots it now attests gone,
    are closed, in a transaction of their own committed before the reservation's: the
    caller holds no lock yet.

    Args:
        owner: The account asking for coaching.

    Returns:
        How many executions were closed; 0 when none could be.
    """
    return await recover_or_leave(
        OrphanWork.FOCUS_COACHING, lambda: _release(owner), user_id=str(owner)
    )


async def _release(owner: UUID) -> int:
    """Close what the dead boots left in the way, in one transaction; then tell it."""
    async with get_db_context() as db:
        dead = await dead_boots(db, await _boots_in_the_way(db, owner))
        if not dead:
            return 0
        rows = await _unclosed(
            db,
            FocusExecution.worker_boot_id.in_(dead),
            FocusExecution.liveness_attested.is_(True),
        )
        await _close_unjoined(db, rows, by_operator=False)
    note_orphan_work_recovered(
        OrphanWork.FOCUS_COACHING,
        count=len(rows),
        user_id=str(owner),
        worker_ids=",".join(sorted(str(boot) for boot in dead)),
    )
    return len(rows)


async def _boots_in_the_way(db: AsyncSession, owner: UUID) -> set[UUID]:
    """The other boots whose attested, unclosed executions would refuse this reservation."""
    attested = select(FocusExecution.worker_boot_id).where(
        FocusExecution.closed_at.is_(None),
        FocusExecution.liveness_attested.is_(True),
        FocusExecution.worker_boot_id != WORKER_BOOT_ID,
    )
    unclosed = await db.scalar(
        select(func.count()).select_from(FocusExecution).where(FocusExecution.closed_at.is_(None))
    )
    if (unclosed or 0) >= settings.focus_producers_max:
        return set(await db.scalars(attested.distinct()))
    return set(await db.scalars(attested.where(FocusExecution.user_id == owner)))


async def _unclosed(db: AsyncSession, *where: ColumnElement[bool]) -> Sequence[FocusExecution]:
    """Lock the matching unclosed executions; one closed meanwhile is no longer matched."""
    return (
        await db.scalars(
            select(FocusExecution)
            .where(FocusExecution.closed_at.is_(None), *where)
            .order_by(FocusExecution.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()


async def _close_unjoined(
    db: AsyncSession, rows: Sequence[FocusExecution], *, by_operator: bool
) -> None:
    """Close executions their producer never joined, and erase their private payload.

    ``operator_closed`` records an operator's attestation; a close the server attested
    leaves it false, and reads as ``revoked_at == closed_at`` with no operator.
    """
    now = await database_now(db)
    for execution in rows:
        execution.phase = "closed"
        execution.outcome = "not_sent" if execution.dispatched_at is None else "unknown"
        execution.usage_state = "not_sent" if execution.dispatched_at is None else "unavailable"
        execution.closed_at = execution.revoked_at = now
        execution.operator_closed = by_operator
        payload = await db.get(FocusAttempt, execution.id)
        if payload is not None:
            payload.input_encrypted = payload.result_encrypted = None
            payload.source_ticket_id = None
    for account in sorted({row.user_id for row in rows}):
        await get_account_exports().invalidate(db, account)
