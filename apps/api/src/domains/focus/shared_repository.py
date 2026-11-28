"""Canonical policy/account/pair/focus lock order for invitation-only rhythms."""

from dataclasses import dataclass
from datetime import datetime
from itertools import combinations
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import FOCUS_LOCK_SCOPE
from src.domains.focus.errors import refuse
from src.domains.focus.repository import database_now
from src.domains.focus.shared_models import FocusMembership, FocusRhythm
from src.domains.peers.models import PeerConnection, canonical_pair
from src.domains.system_settings.fence import lock_setting
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.system_settings.registry import decode_bool
from src.domains.users.models import User
from src.infrastructure.database.owner_lock import hold_owner_lock

POLICY_KEYS = (SystemSettingKey.CAPABILITY_FOCUS_ENABLED, SystemSettingKey.CAPABILITY_PEERS_ENABLED)


@dataclass(frozen=True)
class SharingPolicy:
    """Fresh, fenced native policy generations; an off/on cycle changes authority."""

    enabled: bool
    focus: int
    peers: int


async def sharing_policy(db: AsyncSession) -> SharingPolicy:
    """Lock canonical setting keys before every account, including absent defaults."""
    for key in sorted(POLICY_KEYS, key=lambda item: item.value):
        await lock_setting(db, key)
    rows = {
        row.key: row
        for row in (
            await db.scalars(select(SystemSetting).where(SystemSetting.key.in_(POLICY_KEYS)))
        ).all()
    }
    enabled = (
        settings.focus_enabled
        and settings.peers_enabled
        and all(decode_bool(row.value) for row in rows.values())
    )
    return SharingPolicy(
        enabled,
        rows[POLICY_KEYS[0]].revision if POLICY_KEYS[0] in rows else 0,
        rows[POLICY_KEYS[1]].revision if POLICY_KEYS[1] in rows else 0,
    )


@dataclass
class AuthorizedRhythm:
    """Server-only locked authority; projections cannot be built from a request payload."""

    row: FocusRhythm
    members: list[FocusMembership]
    users: dict[UUID, User]
    pairs: set[tuple[UUID, UUID]]
    policy: SharingPolicy
    now: datetime

    def member(self, owner: UUID) -> FocusMembership:
        """Find the reader in the bounded membership set, with neutral absence."""
        for member in self.members:
            if member.user_id == owner:
                return member
        refuse("focus_shared_unavailable", 404)

    def accepted(self, identities: set[UUID]) -> bool:
        """Every pair must still be accepted, not only each peer and the organizer."""
        return all(
            canonical_pair(first, second) in self.pairs
            for first, second in combinations(sorted(identities), 2)
        )


async def lock_rhythm(
    db: AsyncSession, owner: UUID, identity: UUID, extra: UUID | None = None
) -> AuthorizedRhythm:
    """Lock a fixed observed account set and refuse, never extend it after a race."""
    policy = await sharing_policy(db)
    observed = set(
        (
            await db.scalars(
                select(FocusMembership.user_id).where(FocusMembership.rhythm_id == identity)
            )
        ).all()
    )
    if owner not in observed:
        refuse("focus_shared_unavailable", 404)
    identities = observed | ({extra} if extra else set())
    users = {
        row.id: row
        for row in (
            await db.scalars(
                select(User)
                .where(User.id.in_(identities))
                .order_by(User.id)
                .with_for_update(key_share=True)
                .execution_options(populate_existing=True)
            )
        ).all()
    }
    if owner not in users or not users[owner].is_active or users[owner].is_deleted:
        refuse("focus_shared_unavailable", 404)
    pairs = set()
    for first, second in combinations(sorted(identities), 2):
        row = await db.scalar(
            select(PeerConnection)
            .where(PeerConnection.user_a_id == first, PeerConnection.user_b_id == second)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is not None and row.status == "accepted":
            pairs.add((first, second))
    for identity_owner in sorted(identities):
        await hold_owner_lock(db, FOCUS_LOCK_SCOPE, identity_owner)
    rhythm = await db.scalar(
        select(FocusRhythm)
        .where(FocusRhythm.id == identity)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if rhythm is None:
        refuse("focus_shared_unavailable", 404)
    members = list(
        (
            await db.scalars(
                select(FocusMembership)
                .where(FocusMembership.rhythm_id == identity)
                .order_by(FocusMembership.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    if {row.user_id for row in members} != observed:
        refuse("focus_revision_conflict")
    return AuthorizedRhythm(rhythm, members, users, pairs, policy, await database_now(db))


def detach(scope: AuthorizedRhythm, member: FocusMembership) -> None:
    """Leave sharing without touching the independent personal deadline."""
    member.state = "left"
    member.revision += 1
    scope.row.revision += 1
    if member.organizer:
        scope.row.admission_closed = True
        if scope.row.state == "lobby":
            scope.row.state = "closed"
            for other in scope.members:
                other.state = "left"
                other.revision += 1


def reconcile_shared(scope: AuthorizedRhythm) -> None:
    """Expired consent and native policy cycles never silently reattach a participant."""
    due = scope.row.expires_at <= scope.now or scope.row.state == "closed"
    for member in scope.members:
        actor = scope.users.get(member.user_id)
        invalid = (
            due
            or (member.state == "invited" and member.expires_at <= scope.now)
            or not scope.policy.enabled
            or actor is None
            or not actor.is_active
            or actor.is_deleted
        )
        stale = (member.focus_revision, member.peers_revision) != (
            scope.policy.focus,
            scope.policy.peers,
        )
        if member.state != "left" and (invalid or stale):
            detach(scope, member)
