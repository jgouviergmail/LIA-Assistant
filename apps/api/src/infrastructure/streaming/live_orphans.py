"""Live work left by a dead worker is freed by whoever needs it (ADR-378 amendment 2026-12-04).

A Live reservation is the account's one voice slot, and may hold one of the instance's
awake slots. Each request a session serves is a contribution with its own worker boot; a
boot killed outright never joins its contribution, and the reservation can then neither
close nor give its slot back — until now, until an operator recovered it
(``live_recovery``). Each contribution now records whether the server saw its boot
holding its liveness lock when it was created (``liveness_attested``); once that lock
is free, the server has attested the boot's session gone.

Nothing sweeps, nothing reads an age. Only someone who needs a reservation asks: the
account's next Live start or reset (``live_binding.prepare_live_retirement``), its
training start or run, its erasure — and, for an awake slot, a start or a wake that
finds every slot taken (:func:`make_room_for_live`). Each runs the operator's own
transition for the dead boots alone (``release_dead_contributions``), in a transaction
of its own, then releases a closed reservation's Redis record after the commit
(ADR-304). A dead boot's contribution refuses every later act of its former owner, so a
boot that outlived its session interrupts its voice work and corrupts nothing.
"""

from uuid import UUID

from sqlalchemy import func, select

from src.core.config import settings
from src.core.conversation_execution import ReservationWorkPhase
from src.core.orphan_work import OrphanWork
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.conversations.live_models import LiveReservation
from src.domains.conversations.reservation_models import ConversationReservationWork
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import (
    dead_boots,
    note_orphan_work_recovered,
    recover_or_leave,
)
from src.infrastructure.streaming.reservation_work import release_closed_record


async def release_dead_live_work(owner_id: UUID) -> int:
    """Free the account's Live reservation of the work dead workers left unfinished in it.

    Owned through cancellation once started; never raises anything but that
    cancellation: the reservation stays as the caller found it when a step cannot run.

    Args:
        owner_id: The account someone needs a voice slot for.

    Returns:
        How many contributions of dead boots were closed.
    """
    return await recover_or_leave(
        OrphanWork.LIVE_SESSION, lambda: _release(owner_id), user_id=str(owner_id)
    )


async def make_room_for_live() -> int:
    """When every awake slot is taken, free the ones sessions left by dead workers hold.

    A slot comes back when its reservation closes, or when its release was already
    requested; a session that may still be talking keeps it. Never raises anything but
    a cancellation.

    Returns:
        How many reservations had contributions of dead boots closed.
    """
    return await recover_or_leave(OrphanWork.LIVE_SESSION, _make_room)


async def _make_room() -> int:
    """Read who holds the slots with dead boots' work unfinished, then free each account."""
    async with get_db_context() as db:
        held = await db.scalar(
            select(func.count()).select_from(LiveReservation).where(LiveReservation.capacity_held)
        )
        if (held or 0) < settings.live_max_concurrent_sessions:
            return 0
        work = ConversationReservationWork
        owners = sorted(
            await db.scalars(
                select(LiveReservation.user_id)
                .join(work, work.activity_id == LiveReservation.id)
                .where(
                    LiveReservation.capacity_held,
                    work.phase != ReservationWorkPhase.CLOSED,
                    work.liveness_attested.is_(True),
                    work.worker_id != WORKER_BOOT_ID,
                )
                .distinct()
            )
        )
    freed = 0
    for owner in owners:
        freed += int(await release_dead_live_work(owner) > 0)
    return freed


async def _release(owner_id: UUID) -> int:
    """Close the dead boots' contributions, then release a closed reservation's record."""
    async with get_db_context() as db:
        repository = ConversationReservationRepository(db)
        admission = await repository.active_admission(owner_id)
        if admission is None:
            return 0
        dead = await dead_boots(db, await repository.attested_contributors(admission))
        if not dead:
            return 0
        released, closed = await repository.release_dead_contributions(admission, dead)
    if not released:
        return 0
    if closed:
        await release_closed_record(admission)
    note_orphan_work_recovered(
        OrphanWork.LIVE_SESSION,
        user_id=str(owner_id),
        activity_id=str(admission.activity_id),
        worker_ids=",".join(sorted(str(boot) for boot in dead)),
        contributions=released,
        reservation_closed=closed,
    )
    return released
