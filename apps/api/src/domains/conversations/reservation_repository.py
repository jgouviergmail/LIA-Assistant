"""One short transaction admits, fences or settles cross-worker voice work."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import LIVE_CAPACITY_LOCK_SCOPE
from src.core.conversation_execution import (
    ExecutionPhase,
    ExecutionRevoked,
    LiveAdmission,
    LiveCapacityFull,
    ReservationPurpose,
    ReservationWorkPhase,
    ReservedWork,
    RunAdmission,
    TrainingLiveTarget,
)
from src.core.repository import BaseRepository
from src.core.security.utils import decrypt_data, encrypt_data
from src.core.training_live import training_live
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.conversations.live_authority import (
    detached,
    hold_destination,
    hold_live_admission,
    native_admission,
    owned,
    require_free_live,
    sync_ordinary_phase,
)
from src.domains.conversations.live_models import ConversationReservationRecap, LiveReservation
from src.domains.conversations.reservation_models import ConversationReservationWork
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock
from src.infrastructure.database.worker_liveness import boot_holds_its_lock


class ConversationReservationRepository(BaseRepository[ConversationReservationWork]):
    """Flush only; no caller may hold these locks across a network operation."""

    def __init__(self, db: AsyncSession) -> None:
        """Use the caller's short session for both work and reservation transitions."""
        super().__init__(db, ConversationReservationWork)

    async def open_training(
        self,
        owner: UUID,
        attempt: UUID,
        revision: int,
        *,
        session_id: str,
        run_id: str,
        worker_id: UUID,
    ) -> ReservedWork:
        """Claim the same native account slot with no ordinary discussion or graph child."""
        await hold_live_admission(self.db, owner)
        await require_free_live(self.db, owner)
        target = await training_live().prepare(self.db, owner, attempt, revision, UUID(session_id))
        parent = LiveReservation(
            user_id=owner,
            feature=target.feature,
            attempt_id=target.attempt_id,
            attempt_revision=target.revision,
            generation=target.generation,
            capability_revision=target.capability_revision,
            source_revision=target.source_revision,
            live_capability_revision=target.live_capability_revision,
            worker_id=worker_id,
            stream_id=session_id,
            run_id=run_id,
        )
        self.db.add(parent)
        await self.db.flush()
        return await self._new(await detached(self.db, parent), worker_id, "opening")

    async def load(
        self, owner_id: UUID, activity_id: UUID | None, session_id: str
    ) -> LiveAdmission:
        """Recover private authority from the server-owned record, never from a client token."""
        statement = select(LiveReservation)
        if activity_id is not None:
            statement = statement.where(LiveReservation.id == activity_id)
        row = await self.db.scalar(
            statement.where(
                LiveReservation.user_id == owner_id,
                LiveReservation.stream_id == session_id,
                LiveReservation.phase.in_((ExecutionPhase.RUNNING, ExecutionPhase.DRAINING)),
            ).execution_options(populate_existing=True)
        )
        if row is None:
            raise ExecutionRevoked()
        return await detached(self.db, row)

    async def is_closed(self, admission: RunAdmission | LiveAdmission) -> bool:
        """Read the exact reservation's explicit close, never infer it from a missing cache."""
        phase = await self.db.scalar(select(LiveReservation.phase).where(*owned(admission)))
        return phase == ExecutionPhase.CLOSED

    async def is_closed_session(self, owner: UUID, activity: UUID, session_id: str) -> bool:
        """Check a server-owned Redis binding before removing only that record's token."""
        return bool(
            await self.db.scalar(
                select(
                    exists().where(
                        LiveReservation.user_id == owner,
                        LiveReservation.id == activity,
                        LiveReservation.stream_id == session_id,
                        LiveReservation.phase == ExecutionPhase.CLOSED,
                    )
                )
            )
        )

    async def is_closing(self, owner: UUID) -> bool:
        """Whether the owner's voice slot is held by a session that is closing its books.

        A closing keeps the slot until the last of its work has joined (a direct
        session's words leave as a chat turn): nothing is left to end, and a start
        is told to come back rather than « a session is in progress ».
        """
        return bool(
            await self.db.scalar(
                select(
                    exists().where(
                        LiveReservation.user_id == owner,
                        LiveReservation.phase == ExecutionPhase.DRAINING,
                    )
                )
            )
        )

    async def active_admission(self, owner_id: UUID) -> LiveAdmission | None:
        """Read the owner's private voice reservation for cache reconciliation only."""
        row = await self.db.scalar(
            select(LiveReservation)
            .where(
                LiveReservation.user_id == owner_id,
                LiveReservation.phase != ExecutionPhase.CLOSED,
            )
            .execution_options(populate_existing=True)
        )
        return await detached(self.db, row) if row is not None else None

    async def _parent(
        self, admission: RunAdmission | LiveAdmission, *, require_source: bool = True
    ) -> LiveReservation:
        """Serialize child admission and the final close in the common lock order."""
        if require_source:
            await hold_destination(self.db, admission)
        row = await self.db.scalar(
            select(LiveReservation)
            .where(*owned(admission))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None or (require_source and row.revoked_at is not None):
            raise ExecutionRevoked()
        if require_source and await detached(self.db, row) != native_admission(admission):
            raise ExecutionRevoked()
        return row

    async def _new(
        self, admission: RunAdmission | LiveAdmission, worker_id: UUID, purpose: ReservationPurpose
    ) -> ReservedWork:
        """Create a uniquely owned contribution while the parent is locked."""
        authority = native_admission(admission)
        if purpose == "relay":
            authority.require_ordinary()
        row = ConversationReservationWork(
            activity_id=admission.activity_id,
            user_id=authority.owner_id,
            worker_id=worker_id,
            purpose=purpose,
            # The server attests, in this very transaction, that the contributing boot
            # holds its liveness lock: only then is the contribution closed without an
            # operator once that boot is gone (ADR-378 amendment 2026-12-04).
            liveness_attested=await boot_holds_its_lock(self.db, worker_id),
        )
        self.db.add(row)
        await self.db.flush()
        return ReservedWork(
            native_admission(admission), row.id, row.worker_id, row.owner_token, row.purpose
        )

    async def begin(
        self,
        admission: RunAdmission | LiveAdmission,
        *,
        worker_id: UUID,
        purpose: ReservationPurpose,
    ) -> ReservedWork:
        """Admit work only while the session still accepts new requests."""
        parent = await self._parent(admission)
        if parent.phase != ExecutionPhase.RUNNING:
            raise ExecutionRevoked()
        return await self._new(admission, worker_id, purpose)

    async def require_open(self, admission: RunAdmission | LiveAdmission) -> None:
        """Validate a delegation before the graph claims its own independent slot."""
        parent = await self._parent(admission)
        if parent.phase != ExecutionPhase.RUNNING:
            raise ExecutionRevoked()

    async def begin_closing(
        self, admission: RunAdmission | LiveAdmission, *, worker_id: UUID
    ) -> ReservedWork:
        """Claim one closing and stop new requests before any closing effect begins."""
        # Privacy withdrawal must never prevent the native owner from joining
        # and closing its transport. Closing grants no content publication.
        parent = await self._parent(
            admission,
            require_source=not isinstance(
                native_admission(admission).destination, TrainingLiveTarget
            ),
        )
        if parent.phase != ExecutionPhase.RUNNING:
            raise ExecutionRevoked()
        opening = await self.db.scalar(
            select(
                exists().where(
                    ConversationReservationWork.activity_id == parent.id,
                    ConversationReservationWork.purpose == "opening",
                    ConversationReservationWork.phase != ReservationWorkPhase.CLOSED,
                )
            )
        )
        if opening and not isinstance(native_admission(admission).destination, TrainingLiveTarget):
            raise ExecutionRevoked()
        parent.phase = ExecutionPhase.DRAINING
        await sync_ordinary_phase(self.db, parent)
        return await self._new(admission, worker_id, "closing")

    async def _work(
        self, work: ReservedWork, *, include_unknown: bool = False
    ) -> ConversationReservationWork | None:
        """A stale token, another worker or an already closed task authorizes nothing."""
        row = ConversationReservationWork
        result = await self.db.execute(
            select(ConversationReservationWork)
            .where(
                row.id == work.id,
                row.activity_id == work.admission.activity_id,
                row.worker_id == work.worker_id,
                row.owner_token == work.owner_token,
                row.purpose == work.purpose,
                row.phase.in_(
                    (ReservationWorkPhase.RUNNING, ReservationWorkPhase.UNKNOWN)
                    if include_unknown
                    else (ReservationWorkPhase.RUNNING,)
                ),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def require_current(self, work: ReservedWork, *, accepting: bool = False) -> None:
        """Hold the generation and exact live child through a short publication transaction."""
        await self._require_current_work(work)
        if accepting:
            phase = await self.db.scalar(
                select(LiveReservation.phase).where(*owned(work.admission))
            )
            if phase != ExecutionPhase.RUNNING:
                raise ExecutionRevoked()

    async def claim_capacity(self, work: ReservedWork, *, maximum: int) -> None:
        """Atomically reserve one awake connection before its first provider effect.

        Parent/source locks precede the instance fence. The count reads no row
        lock, so another owner's release never waits on this fence. No TTL
        releases capacity: a stopped connection releases only after every
        contribution joins. A second concurrent wake cannot claim the same slot.
        """
        parent = await self._parent(work.admission)
        if (
            parent.phase != ExecutionPhase.RUNNING
            or parent.capacity_held
            or work.purpose not in ("opening", "request")
            or await self._work(work) is None
        ):
            raise ExecutionRevoked()
        await hold_owner_lock(self.db, LIVE_CAPACITY_LOCK_SCOPE, INSTANCE_OWNER)
        count = await self.db.scalar(
            select(func.count()).select_from(LiveReservation).where(LiveReservation.capacity_held)
        )
        if maximum < 1 or count is None or count >= maximum:
            raise LiveCapacityFull()
        parent.capacity_held = True
        parent.capacity_release_pending = False
        await self.db.flush()

    async def release_capacity_when_joined(self, work: ReservedWork) -> None:
        """A known closed browser requests release; unfinished or unknown work still counts."""
        parent = await self._parent(work.admission, require_source=False)
        if await self._work(work, include_unknown=True) is None:
            raise ExecutionRevoked()
        if parent.capacity_held:
            parent.capacity_release_pending = True
        await self.db.flush()

    async def _require_current_work(self, work: ReservedWork) -> ConversationReservationWork:
        """Return the owned work row under the same authority as publication."""
        parent = await self._parent(work.admission)
        if parent.phase not in (ExecutionPhase.RUNNING, ExecutionPhase.DRAINING):
            raise ExecutionRevoked()
        row = await self._work(work)
        if row is None:
            raise ExecutionRevoked()
        return row

    async def record_standby_result(self, work: ReservedWork, recap: str | None) -> bool:
        """Accept a relay result once, holding its session through card publication."""
        work.admission.require_ordinary()
        if work.purpose != "relay":
            raise ExecutionRevoked()
        row = await self._require_current_work(work)
        if row.standby_relay_settled:
            return False
        row.standby_relay_settled = True
        if recap:
            self.db.add(
                ConversationReservationRecap(
                    work_id=work.id,
                    execution_id=work.admission.activity_id,
                    content_encrypted=encrypt_data(recap),
                )
            )
        await self.db.flush()
        return True

    async def take_standby_recaps(self, work: ReservedWork) -> list[str]:
        """Consume only this reservation's pending recaps in the card's transaction."""
        work.admission.require_ordinary()
        await self.require_current(work)
        row = ConversationReservationRecap
        pending = await self.db.scalars(
            select(row)
            .where(row.execution_id == work.admission.activity_id)
            .order_by(row.created_at, row.id)
        )
        recaps: list[str] = []
        for entry in pending:
            recaps.append(decrypt_data(entry.content_encrypted))
            await self.db.delete(entry)
        return recaps

    async def _close(self, parent: LiveReservation, now: datetime) -> None:
        """Settle ordinary protection and discard its temporary prose in the same transaction."""
        if parent.ordinary_execution_id is not None:
            await self.db.execute(
                delete(ConversationReservationRecap).where(
                    ConversationReservationRecap.execution_id == parent.ordinary_execution_id,
                )
            )
        parent.phase, parent.closed_at = ExecutionPhase.CLOSED, now
        parent.capacity_held = parent.capacity_release_pending = False
        await sync_ordinary_phase(self.db, parent)

    async def fork(
        self, work: ReservedWork, *, worker_id: UUID, purpose: ReservationPurpose
    ) -> ReservedWork:
        """Commit the final relay before its parent may settle, even during closing."""
        await self.require_current(work)
        return await self._new(work.admission, worker_id, purpose)

    async def finish(self, work: ReservedWork) -> bool:
        """Acknowledge one joined task; only the last closing child releases the target."""
        parent = await self._parent(work.admission, require_source=False)
        if parent.phase not in (
            ExecutionPhase.RUNNING,
            ExecutionPhase.DRAINING,
            ExecutionPhase.RECOVERING,
        ):
            return False
        row = await self._work(work)
        if row is None:
            return False
        row.phase = ReservationWorkPhase.CLOSED
        row.closed_at = datetime.now(UTC)
        await self.db.flush()
        outstanding = await self.db.scalar(
            select(
                exists().where(
                    ConversationReservationWork.activity_id == parent.id,
                    ConversationReservationWork.phase != ReservationWorkPhase.CLOSED,
                )
            )
        )
        if parent.phase == ExecutionPhase.DRAINING and not outstanding:
            await self._close(parent, datetime.now(UTC))
        elif parent.capacity_release_pending and not outstanding:
            parent.capacity_held = parent.capacity_release_pending = False
        await self.db.flush()
        return True

    async def abandon_unstarted(self, work: ReservedWork) -> None:
        """Compensate a joined admission whose body never started.

        A lost commit acknowledgment may have rolled the entire admission back.
        A closing that never started must reopen the existing session rather
        than discard its transcript. Unknown provider work is never released.
        """
        try:
            parent = await self._parent(work.admission, require_source=False)
        except ExecutionRevoked:
            return
        if await self._work(work) is None:
            return
        if work.purpose == "closing" and parent.phase == ExecutionPhase.DRAINING:
            parent.phase = ExecutionPhase.RUNNING
        elif work.purpose == "opening" and parent.phase == ExecutionPhase.RUNNING:
            parent.phase = ExecutionPhase.DRAINING
        await sync_ordinary_phase(self.db, parent)
        await self.db.flush()
        await self.finish(work)

    async def close_failed_opening(self, work: ReservedWork) -> None:
        """Release a known failed start, retaining any quarantined provider outcome."""
        if work.purpose != "opening":
            raise ValueError("Only an opening contribution may close a failed start")
        await self.abandon_unstarted(work)

    async def mark_unknown(self, work: ReservedWork) -> None:
        """An unacknowledged provider act stays quarantined; it is never silently retried."""
        parent = await self._parent(work.admission, require_source=False)
        row = await self._work(work, include_unknown=True)
        if (
            row is not None
            and row.phase == ReservationWorkPhase.UNKNOWN
            and parent.phase == ExecutionPhase.RECOVERING
        ):
            return
        if row is None or parent.phase not in (
            ExecutionPhase.RUNNING,
            ExecutionPhase.DRAINING,
            ExecutionPhase.RECOVERING,
        ):
            raise ExecutionRevoked()
        row.phase = ReservationWorkPhase.UNKNOWN
        parent.phase = ExecutionPhase.RECOVERING
        await sync_ordinary_phase(self.db, parent)
        await self.db.flush()

    async def retire_idle(self, admission: RunAdmission | LiveAdmission) -> bool:
        """Revoke a missing browser's slot only when SQL proves there is no actual work.

        The caller first establishes a missing Redis record or an inactive
        account. Neither fact proves a worker ended: the complete child table
        must be empty of unfinished contributions under the same parent lock.
        """
        parent = await self._parent(admission, require_source=False)
        if parent.phase == ExecutionPhase.CLOSED:
            return True
        if parent.phase == ExecutionPhase.RECOVERING:
            return False
        outstanding = await self.db.scalar(
            select(
                exists().where(
                    ConversationReservationWork.activity_id == parent.id,
                    ConversationReservationWork.phase != ReservationWorkPhase.CLOSED,
                )
            )
        )
        if outstanding:
            return False
        await self._close(parent, datetime.now(UTC))
        await self.db.flush()
        return True

    async def quarantine(self, admission: RunAdmission | LiveAdmission) -> None:
        """An operator withdraws new work without claiming that any worker has stopped."""
        parent = await self._parent(admission, require_source=False)
        if parent.phase != ExecutionPhase.CLOSED:
            parent.phase = ExecutionPhase.RECOVERING
            await sync_ordinary_phase(self.db, parent)
            await self.db.flush()

    async def outstanding_workers(self, admission: RunAdmission | LiveAdmission) -> frozenset[UUID]:
        """Name every actual unjoined worker, not just the session's original boot."""
        return frozenset(
            await self.db.scalars(
                select(ConversationReservationWork.worker_id).where(
                    ConversationReservationWork.activity_id == admission.activity_id,
                    ConversationReservationWork.phase != ReservationWorkPhase.CLOSED,
                )
            )
        )

    async def attested_contributors(
        self, admission: RunAdmission | LiveAdmission
    ) -> frozenset[UUID]:
        """The other boots whose attested contributions to this reservation are unfinished."""
        work = ConversationReservationWork
        return frozenset(
            await self.db.scalars(
                select(work.worker_id)
                .where(
                    work.activity_id == admission.activity_id,
                    work.phase != ReservationWorkPhase.CLOSED,
                    work.liveness_attested.is_(True),
                    work.worker_id != WORKER_BOOT_ID,
                )
                .distinct()
            )
        )

    async def release_dead_contributions(
        self, admission: RunAdmission | LiveAdmission, dead: frozenset[UUID]
    ) -> tuple[int, bool]:
        """Close the unfinished contributions of boots the server attests gone; settle the rest.

        The transition an operator's :meth:`close_stopped` runs, for the dead boots alone:
        a contribution never joined stays unresolved, never replayed. With nothing else
        unfinished, the reservation closes when it was closing, quarantined, or never
        finished opening — whoever opened it never received its session. A running
        session otherwise keeps its browser, and gives back only a slot whose release
        was already requested, as :meth:`finish` would have.

        Args:
            admission: The reservation, locked here before its contributions.
            dead: Boots the server attests gone (``worker_liveness.dead_boots``).

        Returns:
            How many contributions were closed, and whether the reservation now is.
        """
        parent = await self._parent(admission, require_source=False)
        if parent.phase == ExecutionPhase.CLOSED:
            return 0, False
        work = ConversationReservationWork
        abandoned = list(
            await self.db.scalars(
                select(work)
                .where(
                    work.activity_id == parent.id,
                    work.phase != ReservationWorkPhase.CLOSED,
                    work.liveness_attested.is_(True),
                    work.worker_id.in_(dead),
                )
                .order_by(work.id)
                .with_for_update()
            )
        )
        if not abandoned:
            return 0, False
        now = datetime.now(UTC)
        for row in abandoned:
            row.phase, row.closed_at = ReservationWorkPhase.CLOSED, now
        await self.db.flush()
        unfinished = await self.db.scalar(
            select(
                exists().where(
                    work.activity_id == parent.id, work.phase != ReservationWorkPhase.CLOSED
                )
            )
        )
        closed = False
        if not unfinished:
            never_opened = any(row.purpose == "opening" for row in abandoned)
            if never_opened or parent.phase in (ExecutionPhase.DRAINING, ExecutionPhase.RECOVERING):
                await self._close(parent, now)
                closed = True
            elif parent.capacity_release_pending:
                parent.capacity_held = parent.capacity_release_pending = False
        await self.db.flush()
        return len(abandoned), closed

    async def recovery_record(
        self, activity_id: UUID, worker_id: UUID
    ) -> tuple[LiveAdmission, ExecutionPhase]:
        """Read an exact native boot for operator recovery, including training destinations."""
        row = await self.db.scalar(
            select(LiveReservation)
            .where(
                LiveReservation.id == activity_id,
                LiveReservation.worker_id == worker_id,
            )
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise ExecutionRevoked()
        return await detached(self.db, row), row.phase

    async def close_stopped(
        self, admission: RunAdmission | LiveAdmission, *, stopped_workers: set[UUID]
    ) -> bool:
        """Close only a quarantined reservation whose every remaining worker was attested stopped."""
        parent = await self._parent(admission, require_source=False)
        if parent.phase == ExecutionPhase.CLOSED:
            return False
        if parent.phase != ExecutionPhase.RECOVERING:
            raise ValueError("Quarantine the Live reservation before recovery")
        outstanding = list(
            await self.db.scalars(
                select(ConversationReservationWork)
                .where(
                    ConversationReservationWork.activity_id == parent.id,
                    ConversationReservationWork.phase != ReservationWorkPhase.CLOSED,
                )
                .with_for_update()
            )
        )
        if not {row.worker_id for row in outstanding}.issubset(stopped_workers):
            raise ValueError("Every outstanding worker boot must be confirmed stopped")
        now = datetime.now(UTC)
        for row in outstanding:
            row.phase, row.closed_at = ReservationWorkPhase.CLOSED, now
        await self._close(parent, now)
        await self.db.flush()
        return True
