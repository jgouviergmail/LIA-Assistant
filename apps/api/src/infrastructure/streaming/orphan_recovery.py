"""A graph left by a dead worker is freed by whoever needs its account (ADR-378 amendment 2026-12-04).

A worker killed outright (SIGKILL, out of memory, a segfault, a power cut) runs no close:
its graph execution keeps the account occupied, and until 2026-12-04 only the recovery
runbook freed it. Each worker boot now holds a PostgreSQL session lock for its whole life
(``database/worker_liveness.py``), and an execution records whether the server saw its
boot holding it when it was admitted (``liveness_attested``). Once that lock is free, the
server has attested that the boot's session is gone.

Nothing sweeps, nothing reads an age. Only someone who NEEDS the account asks: an
admission that finds it occupied (``reserve_execution``), or a reset or a deletion of one
of its discussions (the cleanup port's ``prepare_owner``). They run the runbook's own
transitions, in its order, with no transaction held across the Redis call (ADR-304):

1. under the owner lock, the occupant is read; one of this boot, not attested, or whose
   boot the server does not attest gone (``worker_liveness.dead_boots``) is really busy,
   and is left alone. Otherwise it is
   quarantined (``recovering``, conditional on its whole identity) and committed: its
   former owner, should it still live, can write nothing guarded from then on;
2. its Redis writes are revoked, within the teardown bound;
3. it is closed and its account settled (``execution_release.close_quarantined``),
   WITHOUT reading the lock again: the decision was taken and fenced in step 1, and a
   boot that took its lock back meanwhile gets nothing back by it.

A step that cannot run leaves the execution as it was — occupied, or quarantined for the
next asker to resume — which is exactly what the caller met before asking.
"""

from uuid import UUID

import structlog

from src.core.constants import CONVERSATION_OWNER_LOCK_SCOPE
from src.core.conversation_execution import ExecutionPhase, RunAdmission
from src.core.orphan_work import OrphanWork
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.infrastructure.database.owner_lock import hold_owner_lock
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import (
    dead_boots,
    note_orphan_work_recovered,
    recover_or_leave,
)
from src.infrastructure.streaming.execution_release import (
    close_quarantined,
    revoke_runtime_writes,
)

logger = structlog.get_logger(__name__)


async def recover_orphaned_execution(owner_id: UUID) -> bool:
    """Free the account's graph execution if PostgreSQL attests its worker boot is gone.

    Owned through cancellation once started: a recovery the caller stops asking for
    still finishes its bounded steps. Never raises anything but that cancellation.

    Args:
        owner_id: The account someone needs.

    Returns:
        Whether an occupant this call found dead is now closed — by this call or by a
        concurrent asker; False when there was none, or when a step could not run.
    """
    freed = await recover_or_leave(
        OrphanWork.CONVERSATION_GRAPH, lambda: _recover(owner_id), user_id=str(owner_id)
    )
    return freed > 0


async def _recover(owner_id: UUID) -> int:
    """Quarantine, revoke, close: the runbook's transitions, attested by the server."""
    admission = await _quarantine_orphan(owner_id)
    if admission is None:
        return 0
    await revoke_runtime_writes(admission)
    closed = await close_quarantined(admission)
    note_orphan_work_recovered(
        OrphanWork.CONVERSATION_GRAPH,
        count=int(closed),
        user_id=str(owner_id),
        activity_id=str(admission.activity_id),
        worker_id=str(admission.worker_id),
    )
    return 1


async def _quarantine_orphan(owner_id: UUID) -> RunAdmission | None:
    """Step 1: under the owner lock, quarantine the occupant whose boot's session is gone.

    Args:
        owner_id: The account.

    Returns:
        The occupant, quarantined and committed; None when the account is really busy
        or free.
    """
    async with get_db_context() as db:
        await hold_owner_lock(db, CONVERSATION_OWNER_LOCK_SCOPE, owner_id)
        repository = ConversationExecutionRepository(db)
        occupant = await repository.attested_occupant(owner_id, besides=WORKER_BOOT_ID)
        if occupant is None:
            return None
        admission, phase = occupant
        if admission.worker_id not in await dead_boots(db, (admission.worker_id,)):
            return None
        # A quarantine an earlier asker committed is resumed as it stands.
        if phase != ExecutionPhase.RECOVERING and not await repository.mark_recovering(admission):
            return None
    logger.warning(
        "conversation_execution_orphan_detected",
        user_id=str(owner_id),
        activity_id=str(admission.activity_id),
        worker_id=str(admission.worker_id),
        phase=phase.value,
    )
    return admission
