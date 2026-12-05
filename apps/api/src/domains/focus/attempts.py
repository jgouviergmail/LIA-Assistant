"""Durable reserve/dispatch/publication ownership; payload expiry never authorizes a retry."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import FOCUS_COACH_INPUT_MAX_CHARS, FOCUS_PRODUCER_LOCK_SCOPE
from src.core.security.utils import decrypt_data, encrypt_data
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.focus import commands
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.attempt_repository import (
    authority_matches,
    interval_authorizes,
    lock_attempt_authority,
    owned_execution,
    purpose_allowed,
)
from src.domains.focus.attempt_schemas import CoachAnswer, CoachRequest
from src.domains.focus.context import selected_ticket
from src.domains.focus.errors import refuse
from src.domains.focus.grants import fingerprint
from src.domains.focus.policy import settle_interval
from src.domains.focus.repository import FocusRepository, apply_timing, database_now, timing
from src.infrastructure.account_exports import get_account_exports
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock
from src.infrastructure.database.worker_liveness import boot_holds_its_lock


@dataclass(frozen=True)
class AttemptReservation:
    """Only the creating owner receives a producer token; replay receives no dispatch."""

    id: UUID
    owner: UUID
    token: UUID
    run_id: str


@dataclass(frozen=True)
class CoachDispatch:
    """Exactly the selected private context, detached before any provider wait."""

    reservation: AttemptReservation
    purpose: str
    selected_text: str
    source_text: str | None
    started_at: datetime


class FocusAttempts:
    """Every method ends at a short SQL transaction owned by its caller."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.intervals = FocusRepository(db)

    async def reserve(
        self, owner: UUID, interval_id: UUID, request: CoachRequest
    ) -> tuple[UUID, AttemptReservation | None]:
        """Reserve bounded capacity once, before an irrevocable external call can begin."""
        digest = fingerprint(str(interval_id) + request.model_dump_json())
        replay = await commands.replay(self.db, owner, request.command_id, digest)
        if replay:
            return replay.result_id, None
        authority = await lock_attempt_authority(self.db, owner, request.ticket_id)
        replay = await commands.replay(self.db, owner, request.command_id, digest)
        if replay:
            return replay.result_id, None
        if not request.consent:
            refuse("focus_consent_required", 403)
        await self._admit_capacity(owner, interval_id, authority.now)
        interval = await self.intervals.owned(owner, interval_id)
        apply_timing(interval, settle_interval(timing(interval), "read", authority.now))
        if (
            interval.revision != request.revision
            or interval.deleted_at is not None
            or interval.expires_at <= authority.now
        ):
            refuse("focus_revision_conflict")
        if not purpose_allowed(request.purpose, interval.phase):
            refuse("focus_invalid_state")
        identity, token = uuid4(), uuid4()
        run_id = "focus_" + identity.hex
        self.db.add(
            FocusExecution(
                id=identity,
                user_id=owner,
                interval_id=interval_id,
                generation=interval.generation,
                run_id=run_id,
                owner_token=token,
                worker_boot_id=WORKER_BOOT_ID,
                # The server attests, in this very transaction, that this boot holds its
                # liveness lock: only then is the slot freed once the boot is gone.
                liveness_attested=await boot_holds_its_lock(self.db, WORKER_BOOT_ID),
                phase="reserved",
                outcome="pending",
                focus_revision=authority.focus_revision,
                coaching_revision=authority.coaching_revision,
                source_revision=authority.source_revision,
                usage_state="pending",
                decision_available=False,
                created_at=authority.now,
                updated_at=authority.now,
            )
        )
        await self.db.flush()
        self.db.add(
            FocusAttempt(
                id=identity,
                user_id=owner,
                interval_id=interval_id,
                purpose=request.purpose,
                input_digest=digest,
                source_kind="ticket" if request.ticket_id else "none",
                source_ticket_id=request.ticket_id,
                source_digest=request.ticket_digest,
                input_encrypted=encrypt_data(request.selected_text),
                expires_at=interval.expires_at,
                created_at=authority.now,
                updated_at=authority.now,
            )
        )
        commands.record(
            self.db,
            owner,
            request.command_id,
            "coach",
            interval_id,
            digest,
            interval.revision,
            identity,
            authority.now,
        )
        return identity, AttemptReservation(identity, owner, token, run_id)

    async def _admit_capacity(self, owner: UUID, interval: UUID, now: datetime) -> None:
        """No queue and no expiry takeover: an unjoined producer continues to occupy capacity."""
        await hold_owner_lock(self.db, FOCUS_PRODUCER_LOCK_SCOPE, INSTANCE_OWNER)
        open_count = await self.db.scalar(
            select(func.count())
            .select_from(FocusExecution)
            .where(FocusExecution.closed_at.is_(None))
        )
        own_open = await self.db.scalar(
            select(FocusExecution.id).where(
                FocusExecution.user_id == owner, FocusExecution.closed_at.is_(None)
            )
        )
        if own_open is not None or (open_count or 0) >= settings.focus_producers_max:
            refuse("focus_coach_busy", 409)
        dispatches = await self.db.scalar(
            select(func.count())
            .select_from(FocusExecution)
            .where(
                FocusExecution.user_id == owner,
                FocusExecution.interval_id == interval,
                FocusExecution.dispatched_at.is_not(None),
            )
        )
        recent = await self.db.scalar(
            select(func.count())
            .select_from(FocusExecution)
            .where(
                FocusExecution.user_id == owner,
                FocusExecution.created_at > now - timedelta(minutes=1),
            )
        )
        if (dispatches or 0) >= settings.focus_attempts_per_interval or (
            recent or 0
        ) >= settings.focus_attempts_per_minute:
            refuse("focus_coach_limit", 429)

    async def claim_dispatch(
        self, reservation: AttemptReservation, *, send: bool = True
    ) -> CoachDispatch:
        """Recheck the same authority immediately before marking the one producer dispatched."""
        payload = await self.db.get(FocusAttempt, reservation.id)
        if payload is None or payload.input_encrypted is None:
            refuse("focus_attempt_revoked", 409)
        authority = await lock_attempt_authority(
            self.db, reservation.owner, payload.source_ticket_id
        )
        interval = (
            await self.intervals.owned(reservation.owner, payload.interval_id)
            if payload.interval_id
            else None
        )
        execution = await owned_execution(self.db, reservation.owner, reservation.id)
        if (
            execution.owner_token != reservation.token
            or execution.phase != "reserved"
            or execution.revoked_at is not None
        ):
            refuse("focus_attempt_revoked", 409)
        if not authority_matches(execution, authority):
            refuse("focus_attempt_revoked", 409)
        if not interval_authorizes(execution, payload, interval, authority.now):
            refuse("focus_attempt_revoked", 409)
        source_text = await self._selected_source(reservation.owner, payload, record_read=not send)
        selected = decrypt_data(payload.input_encrypted)
        if len(selected) + len(source_text or "") > FOCUS_COACH_INPUT_MAX_CHARS:
            refuse("focus_context_too_long", 422)
        if send:
            execution.phase, execution.dispatched_at = "running", authority.now
        return CoachDispatch(reservation, payload.purpose, selected, source_text, authority.now)

    async def _selected_source(
        self, owner: UUID, payload: FocusAttempt, *, record_read: bool
    ) -> str | None:
        """Revalidate the exact selected source before exposing its words to the model."""
        if payload.source_kind == "ticket":
            if payload.source_ticket_id is None:
                refuse("focus_source_unavailable", 404)
            source = await selected_ticket(
                self.db, owner, payload.source_ticket_id, record_read=record_read
            )
            if source.digest != payload.source_digest:
                refuse("focus_source_changed")
            return source.text
        return None

    async def cancel(self, owner: UUID, identity: UUID) -> None:
        """Withdraw publication cross-worker; only the owning producer closes its capacity."""
        execution = await owned_execution(self.db, owner, identity)
        if execution.revoked_at is None:
            execution.revoked_at = await database_now(self.db)
        payload = await self.db.get(FocusAttempt, identity)
        if payload is not None:
            payload.input_encrypted = payload.result_encrypted = None
            payload.source_ticket_id = None
        await get_account_exports().invalidate(self.db, owner)

    async def close(
        self,
        reservation: AttemptReservation,
        *,
        outcome: str,
        usage_state: str,
        decision_available: bool,
    ) -> None:
        """Called after the owned invocation and its finalizers have actually joined."""
        execution = await owned_execution(self.db, reservation.owner, reservation.id)
        if (
            execution.owner_token != reservation.token
            or execution.worker_boot_id != WORKER_BOOT_ID
            or execution.closed_at is not None
        ):
            return
        execution.phase, execution.outcome = "closed", outcome
        execution.closed_at = await database_now(self.db)
        execution.usage_state, execution.decision_available = usage_state, decision_available

    async def publish(self, reservation: AttemptReservation, answer: CoachAnswer) -> bool:
        """Late publication is conditional on live authority; incurred usage is independent."""
        payload = await self.db.get(FocusAttempt, reservation.id)
        if payload is None or payload.input_encrypted is None or payload.interval_id is None:
            return False
        authority = await lock_attempt_authority(
            self.db, reservation.owner, payload.source_ticket_id
        )
        interval = await self.intervals.owned(reservation.owner, payload.interval_id)
        execution = await owned_execution(self.db, reservation.owner, reservation.id)
        valid = (
            execution.owner_token == reservation.token
            and execution.revoked_at is None
            and execution.closed_at is None
            and authority_matches(execution, authority)
            and interval_authorizes(execution, payload, interval, authority.now)
        )
        if payload.source_kind == "ticket":
            if payload.source_ticket_id is None:
                return False
            source = await selected_ticket(self.db, reservation.owner, payload.source_ticket_id)
            valid = valid and source.digest == payload.source_digest
        if valid:
            payload.result_encrypted = encrypt_data(answer.model_dump_json())
        return valid
