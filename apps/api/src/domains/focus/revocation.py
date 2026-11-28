"""SQL-only payload withdrawal, never capacity release or a notification."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import FOCUS_WITHDRAWN_TRACE_SECONDS
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.repository import database_now
from src.domains.workboard.models import WorkboardTicket
from src.infrastructure.account_exports import get_account_exports


async def withdraw_attempts(
    db: AsyncSession,
    *,
    owner: UUID | None = None,
    interval: UUID | None = None,
    ticket: UUID | None = None,
    pending_only: bool = False,
    account_sources: bool = False,
    leave_trace: bool = True,
) -> None:
    """Caller holds the native account/source fence; execution rows precede payload rows.

    A withdrawn payload loses its words at once and its own deadline with them: it
    no longer waits for its session's, which may never come. Its content-free trace
    stays listed for a bounded time, so the person reads that the request was
    cancelled — unless the session itself was erased, when a trace points at nothing.

    Args:
        db: The caller's fenced transaction.
        owner: Withdraw every attempt of this account.
        interval: Withdraw the attempts of this session.
        ticket: Withdraw the attempts derived from this ticket or its children.
        pending_only: Leave published proposals alone.
        account_sources: With ``owner``, include attempts derived from its tickets.
        leave_trace: False when the session itself is erased.

    Raises:
        ValueError: No scope was given.
    """
    query = select(FocusExecution).outerjoin(FocusAttempt, FocusAttempt.id == FocusExecution.id)
    if owner is not None:
        own = FocusExecution.user_id == owner
        if account_sources:
            own = or_(
                own,
                FocusAttempt.source_ticket_id.in_(
                    select(WorkboardTicket.id).where(
                        or_(
                            WorkboardTicket.owner_user_id == owner,
                            WorkboardTicket.assignee_user_id == owner,
                        )
                    )
                ),
            )
        query = query.where(own)
    if interval is not None:
        query = query.where(FocusExecution.interval_id == interval)
    if ticket is not None:
        tree = (
            select(WorkboardTicket.id)
            .where(WorkboardTicket.id == ticket)
            .cte("focus_source_tree", recursive=True)
        )
        tree = tree.union_all(
            select(WorkboardTicket.id).join(tree, WorkboardTicket.parent_id == tree.c.id)
        )
        query = query.where(FocusAttempt.source_ticket_id.in_(select(tree.c.id)))
    if pending_only:
        query = query.where(FocusExecution.closed_at.is_(None))
    if owner is None and interval is None and ticket is None:
        raise ValueError("focus_revocation_requires_scope")
    rows = (
        await db.scalars(query.order_by(FocusExecution.id).with_for_update(of=FocusExecution))
    ).all()
    now = await database_now(db)
    lapse = now + timedelta(seconds=FOCUS_WITHDRAWN_TRACE_SECONDS if leave_trace else 0)
    owners: set[UUID] = set()
    for execution in rows:
        execution.revoked_at = execution.revoked_at or now
        payload = await db.get(FocusAttempt, execution.id)
        if payload is not None:
            payload.input_encrypted = payload.result_encrypted = None
            payload.source_ticket_id = None
            payload.expires_at = min(payload.expires_at, lapse)
        owners.add(execution.user_id)
    for identity in sorted(owners):
        await get_account_exports().invalidate(db, identity)
