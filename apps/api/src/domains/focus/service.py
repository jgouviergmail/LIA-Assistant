"""Private deterministic acts; the caller owns one short transaction, never a model wait."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    FOCUS_COACH_HTTP_CEILING_SECONDS,
    FOCUS_COACH_INPUT_MAX_CHARS,
    FOCUS_DURATION_DEFAULT_SECONDS,
    FOCUS_DURATION_MAX_SECONDS,
    FOCUS_DURATION_MIN_SECONDS,
    FOCUS_HISTORY_PAGE_SIZE,
    FOCUS_INTENTION_MAX_CHARS,
    FOCUS_NEXT_STEP_MAX_CHARS,
    FOCUS_POLL_SECONDS,
)
from src.core.retention import published_deadline
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.focus import commands
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.attempt_reads import read_attempt
from src.domains.focus.attempt_schemas import CoachAnswer
from src.domains.focus.coach_config import coach_config, http_wait_seconds
from src.domains.focus.content import (
    duration_of,
    encrypt_content,
    read_content,
    replace_content,
    session_of,
)
from src.domains.focus.continuation import creation_session
from src.domains.focus.errors import refuse
from src.domains.focus.grants import fingerprint, issue_grant, verify_grant
from src.domains.focus.models import FocusCommandReceipt, FocusInterval, FocusOutcome
from src.domains.focus.policy import FocusTransitionError, prepare_interval, settle_interval
from src.domains.focus.repository import (
    OPEN_CLOCK_PHASES,
    UNFINISHED_PHASES,
    FocusRepository,
    apply_timing,
    database_now,
    lock_owner,
    timing,
)
from src.domains.focus.revocation import withdraw_attempts
from src.domains.focus.schemas import (
    CommandResult,
    CreateInterval,
    FocusBounds,
    FocusCommand,
    GrantView,
    IntervalView,
    OutcomeView,
    OwnerView,
    UpdateOutcome,
)
from src.domains.focus.shared_models import FocusMembership
from src.domains.focus.shared_repository import SharingPolicy, sharing_policy
from src.domains.system_settings.fence import lock_setting
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.system_settings.registry import decode_bool
from src.domains.users.models import User
from src.domains.workboard.detail_queries import read_visible
from src.domains.workboard.mutation_fence import lock_mutation_ticket
from src.infrastructure.account_exports import get_account_exports


class FocusService:
    """Serve one owner's explicitly requested timer and private records."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = FocusRepository(db)

    async def _lock(
        self, owner: UUID, *, new_act: bool = False, ticket: UUID | None = None
    ) -> datetime:
        """Policy before account/pair/source before focus; all time is sampled last."""
        if new_act:
            await lock_setting(self.db, SystemSettingKey.CAPABILITY_FOCUS_ENABLED)
            await require_capability_fresh(self.db, PlatformCapability.FOCUS)
        if ticket is not None:
            if new_act:
                await lock_setting(self.db, SystemSettingKey.CAPABILITY_WORKBOARD_ENABLED)
                await require_capability_fresh(self.db, PlatformCapability.WORKBOARD)
            await lock_mutation_ticket(self.db, owner, ticket)
        await lock_owner(self.db, owner)
        return await database_now(self.db)

    async def grant(self, owner: UUID) -> GrantView:
        """Issue a resource identity; this neither prepares nor starts an interval."""
        now = await self._lock(owner, new_act=True)
        return issue_grant(owner, now)

    async def create(self, owner: UUID, request: CreateInterval) -> CommandResult:
        """Persist one preparation and consume its grant atomically."""
        # Do not reacquire a selected source on replay: it might have been withdrawn.
        # An absent continuation keeps the fingerprint of pre-lineage commands.
        excluded = {"resume_from"} if request.resume_from is None else set()
        digest = fingerprint(request.model_dump_json(exclude=excluded))
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        now = await self._lock(owner, new_act=True, ticket=request.ticket_id)
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        grant = verify_grant(request.grant, owner, request.resource_id, now)
        consumed = await self.db.scalar(
            select(FocusCommandReceipt.id).where(FocusCommandReceipt.grant_nonce == grant.nonce)
        )
        if consumed is not None:
            refuse("focus_grant_used")
        await commands.check_creation_budget(self.db, owner, now)
        rows = await self.repository.reconcile(owner, now)
        # A paused session waits; only a prepared or running one holds the clock.
        if any(row.phase in OPEN_CLOCK_PHASES for row in rows):
            refuse("focus_already_open")
        session = await creation_session(self.db, owner, request, now)
        state = prepare_interval(now, request.duration_seconds, settings.focus_resume_seconds)
        row = FocusInterval(
            id=request.resource_id,
            user_id=owner,
            revision=1,
            generation=1,
            duration_seconds=state.duration_seconds,
            resume_seconds=state.resume_seconds,
            ticket_id=request.ticket_id,
            content_encrypted=encrypt_content(request.content, session),
            created_at=now,
            updated_at=now,
        )
        apply_timing(row, state)
        self.db.add(row)
        await self.db.flush()
        return commands.record(
            self.db,
            owner,
            request.command_id,
            "create",
            row.id,
            digest,
            1,
            row.id,
            now,
            grant.nonce,
        )

    async def command(self, owner: UUID, identity: UUID, request: FocusCommand) -> CommandResult:
        """Apply one optimistic command with safe replay and reserved withdrawal capacity."""
        digest = fingerprint(str(identity) + request.model_dump_json())
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        source = None
        if request.action == "save" and request.coach_attempt_id is not None:
            attempt = await self.db.scalar(
                select(FocusAttempt).where(
                    FocusAttempt.id == request.coach_attempt_id,
                    FocusAttempt.user_id == owner,
                    FocusAttempt.interval_id == identity,
                )
            )
            if attempt is None:
                refuse("focus_attempt_unavailable", 404)
            source = attempt.source_ticket_id
        policy = (
            await sharing_policy(self.db)
            if request.action == "start" or request.duration_seconds is not None
            else None
        )
        now = await self._lock(owner, new_act=request.action in {"start", "resume"}, ticket=source)
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        row = await self.repository.owned(owner, identity)
        self._admit_command(row, request, now)
        if request.action == "resume":
            await self._require_free_clock(owner, identity, now)
        if policy is not None:
            await self._require_solo(owner, identity, policy, now)
        result_id = await self._apply(owner, row, request, now)
        row.revision += 1
        if request.action != "save" or request.content is not None:
            row.generation += 1
            erased = request.action in {"delete", "discard"}
            await withdraw_attempts(
                self.db, interval=row.id, pending_only=not erased, leave_trace=not erased
            )
        return commands.record(
            self.db,
            owner,
            request.command_id,
            request.action,
            identity,
            digest,
            row.revision,
            result_id,
            now,
        )

    def _admit_command(self, row: FocusInterval, request: FocusCommand, now: datetime) -> None:
        """Reconcile the clock and enforce revision, lifecycle and edit allowance together."""
        if row.revision != request.revision:
            refuse("focus_revision_conflict")
        before = timing(row)
        if request.action in {"pause", "stop", "finish", "discard"} and before.phase in {
            "ended",
            "stopped",
            "discarded",
        }:
            refuse("focus_already_settled")
        if request.action == "delete" and row.deleted_at is not None:
            refuse("focus_already_erased", 410)
        apply_timing(row, settle_interval(before, "read", now))
        if request.action not in {"delete", "discard", "stop", "finish", "pause"}:
            if row.deleted_at is not None or row.expires_at <= now or row.content_encrypted is None:
                refuse("focus_expired", 410)
            if row.edits >= settings.focus_edits_per_resource:
                refuse("focus_edit_limit", 429)
            row.edits += 1

    async def _require_free_clock(self, owner: UUID, identity: UUID, now: datetime) -> None:
        """A paused session resumes only while no other one holds the open clock."""
        rows = await self.repository.reconcile(owner, now)
        if any(row.id != identity and row.phase in OPEN_CLOCK_PHASES for row in rows):
            refuse("focus_already_open")

    async def _require_solo(
        self, owner: UUID, identity: UUID, policy: SharingPolicy, now: datetime
    ) -> None:
        """A live shared clock can only be started through participation, never edited alone."""
        if (
            policy.enabled
            and await self.db.scalar(
                select(FocusMembership.id).where(
                    FocusMembership.user_id == owner,
                    FocusMembership.interval_id == identity,
                    FocusMembership.state == "joined",
                    FocusMembership.expires_at > now,
                    FocusMembership.focus_revision == policy.focus,
                    FocusMembership.peers_revision == policy.peers,
                )
            )
            is not None
        ):
            refuse("focus_leave_or_participate")

    async def _apply(
        self, owner: UUID, row: FocusInterval, request: FocusCommand, now: datetime
    ) -> UUID:
        """Keep payload changes separate from the pure clock transition."""
        if request.action == "save":
            if request.content is not None:
                row.content_encrypted = replace_content(
                    row.content_encrypted or "", row.id, request.content
                )
            return await self._save(
                owner, row, now, request.coach_attempt_id, recap_changed=request.content is not None
            )
        if request.action == "edit":
            self._edit(row, request)
        elif request.action == "delete":
            apply_timing(row, settle_interval(timing(row), "discard", now))
            row.content_encrypted, row.ticket_id, row.deleted_at = None, None, now
            # A finished session keeps its deadline through a discard, and a kept one
            # has none: what its owner deletes lapses now, so the next sweep removes it.
            row.expires_at = min(row.expires_at, now)
            if request.delete_saved:
                await self.db.execute(
                    delete(FocusOutcome).where(
                        FocusOutcome.interval_id == row.id, FocusOutcome.user_id == owner
                    )
                )
            await self._invalidate_exports(owner)
        else:
            try:
                apply_timing(row, settle_interval(timing(row), request.action, now))
            except FocusTransitionError:
                refuse("focus_invalid_state")
            if row.phase == "discarded":
                row.content_encrypted, row.ticket_id = None, None
                await self._invalidate_exports(owner)
        return row.id

    def _edit(self, row: FocusInterval, request: FocusCommand) -> None:
        """Edit personal words or a not-yet-started duration without moving its expiry."""
        if request.content is None and request.duration_seconds is None:
            refuse("focus_content_required", 422)
        if request.duration_seconds is not None:
            if row.phase != "prepared":
                refuse("focus_already_started")
            row.duration_seconds = request.duration_seconds
            apply_timing(row, timing(row))
        if request.content is not None:
            row.content_encrypted = replace_content(
                row.content_encrypted or "",
                row.id,
                request.content,
                preparation=row.phase == "prepared",
            )

    async def _save(
        self,
        owner: UUID,
        row: FocusInterval,
        now: datetime,
        coach_id: UUID | None = None,
        *,
        recap_changed: bool = False,
    ) -> UUID:
        """Save a terminal personal copy without changing any ticket or conversation."""
        if row.phase not in {"ended", "stopped"} or row.content_encrypted is None:
            refuse("focus_nothing_to_save")
        existing = await self.db.scalar(
            select(FocusOutcome).where(FocusOutcome.interval_id == row.id)
        )
        coach = None
        if coach_id is not None:
            view = await read_attempt(self.db, owner, coach_id)
            if view.answer is None:
                refuse("focus_attempt_unavailable", 404)
            coach = encrypt_data(view.answer.model_dump_json())
        if existing is not None:
            if recap_changed:
                refuse("focus_already_saved")
            if coach is not None:
                # This explicit act adds the proposal, never replaces the person's saved words.
                existing.coach_encrypted = coach
                existing.revision += 1
            return existing.id
        count = await self.db.scalar(
            select(func.count()).select_from(FocusOutcome).where(FocusOutcome.user_id == owner)
        )
        if (count or 0) >= settings.focus_saved_max:
            refuse("focus_saved_limit", 429)
        outcome = FocusOutcome(
            id=uuid4(),
            user_id=owner,
            interval_id=row.id,
            ticket_id=row.ticket_id,
            content_encrypted=row.content_encrypted,
            coach_encrypted=coach,
            revision=1,
            created_at=now,
            updated_at=now,
        )
        self.db.add(outcome)
        return outcome.id

    async def _invalidate_exports(self, owner: UUID) -> None:
        """Withdraw old archives atomically with a private erasure."""
        actor = await self.db.get(User, owner)
        if actor is not None:
            actor.extraction_revision = (actor.extraction_revision or 0) + 1
        await get_account_exports().invalidate(self.db, owner)

    async def remove_outcome(
        self, owner: UUID, identity: UUID, *, delete_interval: bool = False
    ) -> None:
        """An owner can always delete a kept copy, even with new acts switched off."""
        await self._lock(owner)
        row = await self.db.scalar(
            select(FocusOutcome).where(FocusOutcome.id == identity, FocusOutcome.user_id == owner)
        )
        if row is None:
            refuse("focus_unavailable", 404)
        if delete_interval and row.interval_id is not None:
            interval = await self.repository.owned(owner, row.interval_id)
            if interval.deleted_at is None:
                await self.command(
                    owner,
                    interval.id,
                    FocusCommand(
                        command_id=uuid4(),
                        revision=interval.revision,
                        action="delete",
                        delete_saved=True,
                    ),
                )
                return
        await self.db.delete(row)
        await self._invalidate_exports(owner)

    async def view(self, owner: UUID, *, offset: int = 0) -> OwnerView:
        """Read retained records independently of creation authority."""
        now = await self._lock(owner)
        rows = await self.repository.reconcile(owner, now)
        raw = await self.db.scalar(
            select(SystemSetting.value).where(
                SystemSetting.key == SystemSettingKey.CAPABILITY_FOCUS_ENABLED
            )
        )
        page, total = await self.repository.page(owner, now, offset, FOCUS_HISTORY_PAGE_SIZE)
        intervals = [
            await self._view_interval(owner, interval, now) for interval, _ in page if interval
        ]
        current = await self._view_current(owner, rows, now)
        saved = [await self._view_outcome(owner, outcome) for _, outcome in page if outcome]
        # A proposal is kept with its session, so it is listed with the page that shows
        # that session; an unfinished producer is always listed, whatever its session.
        shown = {interval.id for interval in intervals}
        if current is not None:
            shown.add(current.id)
        attempts = list(
            (
                await self.db.scalars(
                    select(FocusExecution.id)
                    .outerjoin(FocusAttempt, FocusAttempt.id == FocusExecution.id)
                    .where(
                        FocusExecution.user_id == owner,
                        or_(
                            FocusExecution.closed_at.is_(None),
                            and_(
                                FocusAttempt.expires_at > now,
                                FocusExecution.interval_id.in_(shown),
                            ),
                        ),
                    )
                    .order_by(FocusExecution.created_at.desc(), FocusExecution.id)
                )
            ).all()
        )
        coach_policy = await self.db.scalar(
            select(SystemSetting.value).where(
                SystemSetting.key == SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED
            )
        )
        wait_seconds = http_wait_seconds(coach_config())
        can_create = settings.focus_enabled and (raw is None or decode_bool(raw))
        return OwnerView(
            server_now=now,
            can_create=can_create,
            can_coach=can_create
            and wait_seconds <= FOCUS_COACH_HTTP_CEILING_SECONDS
            and settings.focus_coaching_enabled
            and (coach_policy is None or decode_bool(coach_policy)),
            attempts=[await read_attempt(self.db, owner, identity) for identity in attempts],
            intervals=intervals,
            current=current,
            history_total=total,
            history_offset=offset,
            history_limit=FOCUS_HISTORY_PAGE_SIZE,
            outcomes=saved,
            bounds=FocusBounds(
                duration_default=FOCUS_DURATION_DEFAULT_SECONDS,
                coach_input_chars=FOCUS_COACH_INPUT_MAX_CHARS,
                coach_wait_seconds=wait_seconds,
                duration_min=FOCUS_DURATION_MIN_SECONDS,
                duration_max=FOCUS_DURATION_MAX_SECONDS,
                resume_seconds=settings.focus_resume_seconds,
                intention_chars=FOCUS_INTENTION_MAX_CHARS,
                note_chars=FOCUS_NEXT_STEP_MAX_CHARS,
                saved_max=settings.focus_saved_max,
                poll_seconds=FOCUS_POLL_SECONDS,
            ),
        )

    async def _view_outcome(self, owner: UUID, row: FocusOutcome) -> OutcomeView:
        """Project a retained private recap with the source's current visibility."""
        return OutcomeView(
            id=row.id,
            session=session_of(row.content_encrypted, row.interval_id or row.id),
            interval_id=row.interval_id,
            revision=row.revision,
            coach=(
                CoachAnswer.model_validate_json(decrypt_data(row.coach_encrypted))
                if row.coach_encrypted
                else None
            ),
            created_at=row.created_at,
            content=read_content(row.content_encrypted),
            duration=duration_of(row.content_encrypted),
            ticket_id=await self._visible_ticket(owner, row.ticket_id),
        )

    async def _view_current(
        self, owner: UUID, rows: list[FocusInterval], now: datetime
    ) -> IntervalView | None:
        """Keep the unfinished session reachable independently of the selected history page.

        The open clock (a prepared or running session) comes first; otherwise the
        session paused last, so several waiting sessions show one, never by chance.
        """
        waiting = [
            row
            for row in rows
            if row.phase in UNFINISHED_PHASES and row.expires_at > now and row.deleted_at is None
        ]
        current = next((row for row in waiting if row.phase in OPEN_CLOCK_PHASES), None)
        if current is None and waiting:
            current = max(waiting, key=lambda row: (row.paused_at or row.created_at, row.id))
        return await self._view_interval(owner, current, now) if current else None

    async def update_outcome(self, owner: UUID, identity: UUID, request: UpdateOutcome) -> None:
        """Edit retained words by CAS; repeated submissions cannot grow a receipt table."""
        await self._lock(owner)
        row = await self.db.scalar(
            select(FocusOutcome)
            .where(FocusOutcome.user_id == owner, FocusOutcome.id == identity)
            .with_for_update()
        )
        if row is None:
            refuse("focus_unavailable", 404)
        if row.revision != request.revision:
            refuse("focus_revision_conflict")
        row.content_encrypted = replace_content(
            row.content_encrypted, row.interval_id or row.id, request.content
        )
        row.revision += 1

    async def _visible_ticket(self, owner: UUID, ticket: UUID | None) -> UUID | None:
        """Never offer a stale native ticket reference after reassignment or deletion."""
        return (
            ticket
            if ticket is not None and await read_visible(self.db, ticket, owner) is not None
            else None
        )

    async def _view_interval(self, owner: UUID, row: FocusInterval, now: datetime) -> IntervalView:
        """Project the owner allowlist; never serialize an ORM object's whole dictionary."""
        return IntervalView(
            id=row.id,
            session=session_of(row.content_encrypted, row.id),
            created_at=row.created_at,
            saved=await self.db.scalar(
                select(FocusOutcome.id).where(FocusOutcome.interval_id == row.id)
            )
            is not None,
            revision=row.revision,
            phase=timing(row).phase,
            reason=row.reason,
            duration_seconds=row.duration_seconds,
            duration=duration_of(row.content_encrypted, now, row.deadline_at),
            started_at=row.started_at,
            deadline_at=row.deadline_at,
            paused_at=row.paused_at,
            ended_at=row.ended_at,
            expires_at=published_deadline(row.expires_at),
            ticket_id=await self._visible_ticket(owner, row.ticket_id),
            content=(read_content(row.content_encrypted) if row.content_encrypted else None),
        )
