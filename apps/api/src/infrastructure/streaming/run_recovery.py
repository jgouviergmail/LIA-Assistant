"""Explicit graph recovery after an operator establishes the owning worker's death.

There is intentionally no scheduler, TTL takeover or automatic replay here.
Quarantine removes authority while retaining occupancy. Only the privileged
server command may attest that the exact boot has stopped, then close it. An
execution whose boot PostgreSQL attests is gone is freed without an operator by
``orphan_recovery`` (ADR-378 amendment 2026-12-04); both close through
``execution_release``.
"""

from uuid import UUID

import structlog

from src.core.conversation_execution import ExecutionKind, ExecutionPhase, RunAdmission
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.infrastructure.database.session import get_db_context
from src.infrastructure.streaming.execution_release import (
    close_quarantined,
    revoke_runtime_writes,
)

logger = structlog.get_logger(__name__)


async def inspect_execution(activity_id: UUID, worker_id: UUID) -> ExecutionPhase:
    """Inspect one exact graph without changing it or interpreting heartbeat age."""
    _, phase = await _record(activity_id, worker_id)
    return phase


async def _record(activity_id: UUID, worker_id: UUID) -> tuple[RunAdmission, ExecutionPhase]:
    """Keep operator recovery separate from Live's provider/session closing protocol."""
    async with get_db_context() as db:
        admission, phase = await ConversationExecutionRepository(db).recovery_record(
            activity_id, worker_id
        )
    if admission.kind != ExecutionKind.GRAPH:
        raise ValueError("Voice reservations require their session closing protocol")
    return admission, phase


async def quarantine(activity_id: UUID, worker_id: UUID) -> ExecutionPhase:
    """Commit write revocation before Redis I/O, without claiming the producer ended.

    The owner will observe revocation on its heartbeat or its next guarded
    operation. An external request already sent may still finish: inspect its
    ledger/provider outcome instead of replaying the instruction.
    """
    admission, phase = await _record(activity_id, worker_id)
    if phase == ExecutionPhase.CLOSED:
        return phase
    async with get_db_context() as db:
        await ConversationExecutionRepository(db).mark_recovering(admission)
    logger.warning(
        "conversation_execution_quarantined", activity_id=str(activity_id), worker_id=str(worker_id)
    )
    await revoke_runtime_writes(admission)
    return await inspect_execution(activity_id, worker_id)


async def close_stopped(activity_id: UUID, confirmed_stopped_worker_id: UUID) -> ExecutionPhase:
    """Release one quarantined graph after an explicit operator stop attestation.

    Args:
        activity_id: The exact quarantined invocation, never a whole account.
        confirmed_stopped_worker_id: Boot whose process and owned children the
            operator has verified stopped. A missing heartbeat is NOT proof.

    Returns:
        CLOSED after conditional SQL settlement, including an idempotent retry.

    Raises:
        ValueError: The activity was not quarantined or is a Live reservation.
        ExecutionRevoked: The supplied boot does not own that activity.
        TimeoutError: Redis revocation is unacknowledged; occupancy remains.
    """
    admission, phase = await _record(activity_id, confirmed_stopped_worker_id)
    if phase == ExecutionPhase.CLOSED:
        return phase
    if phase != ExecutionPhase.RECOVERING:
        raise ValueError("Quarantine the graph before confirming its worker stopped")
    await revoke_runtime_writes(admission)
    changed = await close_quarantined(admission)
    logger.warning(
        "conversation_execution_recovered",
        activity_id=str(activity_id),
        worker_id=str(confirmed_stopped_worker_id),
        changed=changed,
        provider_outcome="unresolved",
    )
    return await inspect_execution(activity_id, confirmed_stopped_worker_id)
