"""Silent SQL membership withdrawal inside native privacy transactions."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.focus.shared_models import FocusMembership, FocusRhythm


async def withdraw_members(db: AsyncSession, owners: set[UUID], *, together: bool = False) -> None:
    """Withdraw affected sharing, preserving every independent private interval.

    Native callers already hold their account or peer rows. This callback never
    acquires an earlier account/pair lock and never emits an event. Rhythm rows
    precede their memberships, matching admission's resource lock order.
    """
    observed = (
        await db.execute(
            select(FocusMembership.rhythm_id, FocusMembership.user_id).where(
                FocusMembership.user_id.in_(owners),
                FocusMembership.state.in_(("invited", "joined")),
            )
        )
    ).all()
    candidates: dict[UUID, set[UUID]] = {}
    for rhythm, owner in observed:
        candidates.setdefault(rhythm, set()).add(owner)
    identities = sorted(
        identity for identity, members in candidates.items() if not together or members == owners
    )
    for identity in identities:
        await _withdraw_rhythm(db, identity, owners)


async def _withdraw_rhythm(db: AsyncSession, identity: UUID, owners: set[UUID]) -> None:
    """Lock and close one affected membership set, including a departing host's lobby."""
    rhythm = await db.scalar(
        select(FocusRhythm).where(FocusRhythm.id == identity).with_for_update()
    )
    if rhythm is None:
        return
    members = (
        await db.scalars(
            select(FocusMembership)
            .where(FocusMembership.rhythm_id == identity)
            .order_by(FocusMembership.id)
            .with_for_update()
        )
    ).all()
    affected = [row for row in members if row.user_id in owners and row.state != "left"]
    if any(row.organizer for row in affected):
        rhythm.admission_closed = True
        if rhythm.state == "lobby":
            rhythm.state = "closed"
            affected = list(members)
    for row in affected:
        row.state = "left"
        row.revision += 1
    if affected:
        rhythm.revision += 1
