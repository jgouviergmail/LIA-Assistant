"""Explicit owner-authorized continuation; old or unrelated records never confer lineage."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.focus.content import session_of
from src.domains.focus.errors import refuse
from src.domains.focus.models import FocusInterval, FocusOutcome
from src.domains.focus.schemas import CreateInterval, SessionView


async def creation_session(
    db: AsyncSession, owner: UUID, request: CreateInterval, now: datetime
) -> SessionView:
    """Resolve a source under the caller's account fence before copying its title.

    Args:
        db: The already owner-fenced transaction, never held over a network wait.
        owner: Authenticated account.
        request: Immutable creation request with an optional observed source.
        now: Database time sampled after locks.

    Returns:
        The new independent identity or the explicitly inherited session snapshot.
    """
    source = request.resume_from
    if source is None:
        return SessionView(id=request.resource_id, title=request.content.intention)
    if source.kind == "outcome":
        outcome = await db.scalar(
            select(FocusOutcome)
            .where(FocusOutcome.id == source.id, FocusOutcome.user_id == owner)
            .with_for_update()
        )
        if outcome is None:
            refuse("focus_unavailable", 404)
        if outcome.revision != source.revision:
            refuse("focus_revision_conflict")
        return session_of(outcome.content_encrypted, outcome.interval_id or outcome.id)
    interval = await db.scalar(
        select(FocusInterval)
        .where(FocusInterval.id == source.id, FocusInterval.user_id == owner)
        .with_for_update()
    )
    if interval is None or interval.deleted_at is not None:
        refuse("focus_unavailable", 404)
    if interval.expires_at <= now or interval.content_encrypted is None:
        refuse("focus_expired", 410)
    if interval.revision != source.revision:
        refuse("focus_revision_conflict")
    if interval.phase not in {"ended", "stopped"}:
        refuse("focus_invalid_state")
    return session_of(interval.content_encrypted, interval.id)
