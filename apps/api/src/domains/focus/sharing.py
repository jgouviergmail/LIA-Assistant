"""Explicit peer invitations and independent participation in a common deadline."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import FOCUS_GRANT_SECONDS, FOCUS_INVITEES_MAX, FOCUS_MEMBERS_MAX
from src.domains.focus import commands
from src.domains.focus.errors import refuse
from src.domains.focus.grants import fingerprint, issue_grant, verify_grant
from src.domains.focus.models import FocusCommandReceipt
from src.domains.focus.policy import settle_interval
from src.domains.focus.projections import project_shared
from src.domains.focus.repository import (
    FocusRepository,
    apply_timing,
    database_now,
    lock_owner,
    timing,
)
from src.domains.focus.schemas import CommandResult, GrantView
from src.domains.focus.shared_models import FocusMembership, FocusRhythm
from src.domains.focus.shared_repository import (
    AuthorizedRhythm,
    SharingPolicy,
    detach,
    lock_rhythm,
    reconcile_shared,
    sharing_policy,
)
from src.domains.focus.shared_schemas import (
    CreateRhythm,
    RhythmCommand,
    SharedView,
    SharedWorkspace,
)
from src.infrastructure.database.session import get_db_context


class FocusSharing:
    """A host invites and sets a common end; each participant alone starts their clock."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.intervals = FocusRepository(db)

    async def grant(self, owner: UUID) -> GrantView:
        """A grant never publishes names or creates membership."""
        policy = await sharing_policy(self.db)
        if not policy.enabled:
            refuse("focus_sharing_disabled", 403)
        await lock_owner(self.db, owner)
        return issue_grant(owner, await database_now(self.db), "rhythm")

    async def create(self, owner: UUID, request: CreateRhythm) -> CommandResult:
        """Create one lobby with explicit future-admission consent."""
        digest = fingerprint(request.model_dump_json())
        policy = await sharing_policy(self.db)
        await lock_owner(self.db, owner)
        now = await database_now(self.db)
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old:
            return old
        if not policy.enabled or not request.future_admissions:
            refuse("focus_consent_required", 403)
        grant = verify_grant(request.grant, owner, request.resource_id, now, "rhythm")
        if await self.db.scalar(
            select(FocusCommandReceipt.id).where(FocusCommandReceipt.grant_nonce == grant.nonce)
        ):
            refuse("focus_grant_used")
        await commands.check_creation_budget(self.db, owner, now)
        await self._unjoined(owner, policy, now)
        row = await self.intervals.owned(owner, request.interval_id)
        if (
            row.phase != "prepared"
            or row.revision != request.interval_revision
            or row.expires_at <= now
        ):
            refuse("focus_invalid_state")
        rhythm = FocusRhythm(
            id=request.resource_id,
            revision=1,
            state="lobby",
            duration_seconds=row.duration_seconds,
            expires_at=min(row.expires_at, now + timedelta(seconds=FOCUS_GRANT_SECONDS)),
            admission_closed=False,
            edits=0,
            created_at=now,
            updated_at=now,
        )
        self.db.add(rhythm)
        await self.db.flush()
        self.db.add(
            FocusMembership(
                id=uuid4(),
                user_id=owner,
                rhythm_id=rhythm.id,
                interval_id=row.id,
                state="joined",
                revision=1,
                organizer=True,
                future_admissions=True,
                consent_at=now,
                expires_at=rhythm.expires_at,
                focus_revision=policy.focus,
                peers_revision=policy.peers,
            )
        )
        return commands.record(
            self.db,
            owner,
            request.command_id,
            "rhythm_create",
            rhythm.id,
            digest,
            1,
            rhythm.id,
            now,
            grant.nonce,
        )

    async def _unjoined(self, owner: UUID, policy: SharingPolicy, now: datetime) -> None:
        """Retire stale own consent under the account fence before testing uniqueness.

        Other participants and their rhythm are reconciled by their normal reader;
        this never extends the already acquired account set or edits another row.
        """
        memberships = (
            await self.db.scalars(
                select(FocusMembership)
                .where(FocusMembership.user_id == owner, FocusMembership.state == "joined")
                .with_for_update()
            )
        ).all()
        for member in memberships:
            if member.expires_at <= now or (member.focus_revision, member.peers_revision) != (
                policy.focus,
                policy.peers,
            ):
                member.state = "left"
                member.revision += 1
            else:
                refuse("focus_already_joined")
        await self.db.flush()

    async def command(self, owner: UUID, identity: UUID, request: RhythmCommand) -> CommandResult:
        """Serialize the observed pair set; withdrawal is exempt from the ordinary edit budget."""
        digest = fingerprint(str(identity) + request.model_dump_json())
        scope = await lock_rhythm(
            self.db, owner, identity, request.peer_id if request.action == "invite" else None
        )
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old:
            return old
        reconcile_shared(scope)
        own = scope.member(owner)
        if request.action == "leave" and own.state == "left":
            refuse("focus_already_left", 410)
        if request.action != "leave":
            if scope.row.revision != request.revision:
                refuse("focus_revision_conflict")
            if not scope.policy.enabled or own.state == "left":
                refuse("focus_shared_unavailable", 404)
            if scope.row.edits >= settings.focus_edits_per_resource:
                refuse("focus_edit_limit", 429)
            scope.row.edits += 1
        await self._apply(scope, own, request)
        scope.row.revision += 1
        return commands.record(
            self.db,
            owner,
            request.command_id,
            "rhythm_" + request.action,
            identity,
            digest,
            scope.row.revision,
            identity,
            scope.now,
        )

    async def _apply(
        self, scope: AuthorizedRhythm, own: FocusMembership, request: RhythmCommand
    ) -> None:
        """Dispatch bounded membership acts with no private content projection."""
        if request.action == "leave":
            if own.state != "left":
                detach(scope, own)
            return
        if request.action == "invite":
            await self._invite(scope, own, request)
        elif request.action == "admit":
            await self._admit(scope, own, request)
        else:
            await self._participate(scope, own, request)

    async def _invite(
        self, scope: AuthorizedRhythm, own: FocusMembership, request: RhythmCommand
    ) -> None:
        """Reserve bounded invitation capacity after checking the complete pair set."""
        target = self._invitee(scope, own, request)
        existing = next((row for row in scope.members if row.user_id == target), None)
        if existing is not None:
            # A declined/left invitation never silently regains consent or a new lifetime.
            refuse("focus_invitation_already_used")
        if len(scope.members) - 1 >= FOCUS_INVITEES_MAX:
            refuse("focus_invitation_limit", 429)
        for column, identity in (
            (FocusMembership.user_id, target),
            (FocusMembership.invited_by, own.user_id),
        ):
            count = await self.db.scalar(
                select(func.count())
                .select_from(FocusMembership)
                .where(
                    column == identity,
                    FocusMembership.state == "invited",
                    FocusMembership.expires_at > scope.now,
                )
            )
            if (count or 0) >= FOCUS_INVITEES_MAX:
                refuse("focus_invitation_limit", 429)
        self.db.add(
            FocusMembership(
                user_id=target,
                rhythm_id=scope.row.id,
                invited_by=own.user_id,
                state="invited",
                revision=1,
                organizer=False,
                future_admissions=False,
                expires_at=min(
                    scope.row.expires_at, scope.now + timedelta(seconds=FOCUS_GRANT_SECONDS)
                ),
                focus_revision=scope.policy.focus,
                peers_revision=scope.policy.peers,
            )
        )

    def _invitee(
        self, scope: AuthorizedRhythm, own: FocusMembership, request: RhythmCommand
    ) -> UUID:
        """Only a live host may invite an active peer accepted by every joined participant."""
        target = request.peer_id
        if (
            not own.organizer
            or own.state != "joined"
            or scope.row.admission_closed
            or target is None
            or target == own.user_id
        ):
            refuse("focus_shared_unavailable", 404)
        actor = scope.users.get(target)
        joined = {member.user_id for member in scope.members if member.state == "joined"}
        if (
            actor is None
            or not actor.is_active
            or actor.is_deleted
            or not scope.accepted(joined | {target})
        ):
            refuse("focus_shared_unavailable", 404)
        return target

    async def _admit(
        self, scope: AuthorizedRhythm, own: FocusMembership, request: RhythmCommand
    ) -> None:
        if own.state != "invited" or not request.future_admissions or request.interval_id is None:
            refuse("focus_consent_required", 403)
        joined = {member.user_id for member in scope.members if member.state == "joined"}
        if len(joined) >= FOCUS_MEMBERS_MAX or not scope.accepted(joined | {own.user_id}):
            refuse("focus_shared_unavailable", 404)
        await self._unjoined(own.user_id, scope.policy, scope.now)
        interval = await self.intervals.owned(own.user_id, request.interval_id)
        if (
            interval.phase != "prepared"
            or interval.expires_at <= scope.now
            or interval.revision != request.interval_revision
        ):
            refuse("focus_invalid_state")
        own.state, own.future_admissions, own.consent_at = "joined", True, scope.now
        own.interval_id, own.expires_at = interval.id, scope.row.expires_at
        own.revision += 1

    async def _participate(
        self, scope: AuthorizedRhythm, own: FocusMembership, request: RhythmCommand
    ) -> None:
        if own.state != "joined" or own.interval_id is None:
            refuse("focus_consent_required", 403)
        interval = await self.intervals.owned(own.user_id, own.interval_id)
        if (
            interval.phase != "prepared"
            or interval.expires_at <= scope.now
            or interval.revision != request.interval_revision
        ):
            refuse("focus_invalid_state")
        if scope.row.state == "lobby":
            if not own.organizer:
                refuse("focus_waiting_for_host")
            scope.row.state, scope.row.started_at = "running", scope.now
            scope.row.deadline_at = scope.now + timedelta(seconds=scope.row.duration_seconds)
            scope.row.expires_at = scope.row.deadline_at
            for member in scope.members:
                if member.state == "joined":
                    member.expires_at = scope.row.deadline_at
        if scope.row.deadline_at is None or scope.row.deadline_at <= scope.now:
            refuse("focus_expired", 410)
        # Joining a longer rhythm explicitly adopts its original duration before copying its end.
        interval.duration_seconds = scope.row.duration_seconds
        apply_timing(
            interval,
            settle_interval(
                timing(interval), "start", scope.now, shared_deadline=scope.row.deadline_at
            ),
        )
        interval.revision += 1
        interval.generation += 1

    async def read_one(self, owner: UUID, identity: UUID) -> SharedView | None:
        """Fresh ACL after every hint/poll; silence and absence do not disclose a block."""
        scope = await lock_rhythm(self.db, owner, identity)
        reconcile_shared(scope)
        return project_shared(owner, scope)


async def read_shared_workspace(owner: UUID) -> SharedWorkspace:
    """Each independently fenced rhythm uses its own transaction, never extends another's locks."""
    async with get_db_context() as db:
        ids = list(
            (
                await db.scalars(
                    select(FocusMembership.rhythm_id)
                    .where(
                        FocusMembership.user_id == owner,
                        FocusMembership.state.in_(("invited", "joined")),
                    )
                    .order_by(FocusMembership.rhythm_id)
                )
            ).all()
        )
        now = await database_now(db)
    views = []
    for identity in ids:
        async with get_db_context() as db:
            view = await FocusSharing(db).read_one(owner, identity)
            if view is not None:
                views.append(view)
    return SharedWorkspace(server_now=now, rhythms=views)
