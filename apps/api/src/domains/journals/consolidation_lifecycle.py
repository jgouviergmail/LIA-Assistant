"""Per-account lease and optimistic snapshot for short consolidation settlement."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.llm_config_helper import run_bound_seconds
from src.domains.conversations.exchange_period import said_since
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.journals.consolidation_controls import check_consolidation_work
from src.domains.journals.source_state import portrait_source_state
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context


def consolidation_bound_seconds() -> float:
    """A consolidation's bound: it never ends before its model call may."""
    return run_bound_seconds(
        settings.journal_consolidation_timeout_seconds, "journal_consolidation"
    )


@dataclass(frozen=True)
class ConsolidationSnapshot:
    owner: UUID
    journal_revision: int
    consent_revision: int
    captured_at: datetime
    sources: dict[str, Any]


@dataclass
class ConsolidationAttempt:
    """Caller-local outcome; a refused claim must not reuse an older success."""

    status: str = "failed"


def _refuse(attempt: ConsolidationAttempt | None, status: str) -> None:
    if attempt is not None:
        attempt.status = status


async def _allowed(user: User | None, *, manual: bool) -> bool:
    return bool(
        user
        and user.is_active
        and user.deleted_at is None
        and user.journals_enabled
        and (manual or user.journal_consolidation_enabled)
        and settings.journals_enabled
        and await is_capability_enabled(PlatformCapability.JOURNALS)
    )


async def claim_consolidation(
    user_id: UUID, owner: UUID, *, manual: bool, attempt: ConsolidationAttempt | None = None
) -> ConsolidationSnapshot | None:
    """Only the lease holder may pay for this account's consolidation."""
    async with get_db_context() as db:
        user = await db.scalar(select(User).where(User.id == user_id).with_for_update())
        if not await _allowed(user, manual=manual):
            _refuse(attempt, "disabled")
            return None
        assert user is not None
        await check_consolidation_work(db)
        now = datetime.now(UTC)
        if user.journal_consolidation_held_until and user.journal_consolidation_held_until > now:
            _refuse(attempt, "busy")
            return None
        if not manual and user.journal_last_attempted_at is not None:
            cooldown = now - timedelta(hours=settings.journal_consolidation_cooldown_hours)
            if user.journal_last_attempted_at >= cooldown:
                _refuse(attempt, "busy")
                return None
        if not manual and not await consolidation_needed(db, user):
            _refuse(attempt, "no_op")
            return None
        source_state = await portrait_source_state(db, user)
        user.journal_consolidation_owner = owner
        user.journal_consolidation_held_until = now + timedelta(
            seconds=consolidation_bound_seconds() + 30
        )
        user.journal_last_attempted_at = now
        user.journal_last_attempt_status = "running"
        snapshot = ConsolidationSnapshot(
            owner, user.journal_revision, user.extraction_revision, now, source_state
        )
        await db.commit()
        return snapshot


async def current_snapshot(
    db: AsyncSession,
    user_id: UUID,
    snapshot: ConsolidationSnapshot,
    *,
    manual: bool,
    lock: bool = False,
) -> User | None:
    """Check consent, rule work and all source identities at the paid/write boundaries."""
    query = select(User).where(User.id == user_id).execution_options(populate_existing=True)
    if lock:
        query = query.with_for_update()
    user = await db.scalar(query)
    if not await _allowed(user, manual=manual):
        return None
    assert user is not None
    await check_consolidation_work(db)
    if (
        user.journal_consolidation_owner != snapshot.owner
        or user.journal_consolidation_held_until is None
        or user.journal_consolidation_held_until <= datetime.now(UTC)
        or user.journal_revision != snapshot.journal_revision
        or user.extraction_revision != snapshot.consent_revision
        or await portrait_source_state(db, user) != snapshot.sources
    ):
        return None
    return user


async def finish_attempt(user_id: UUID, snapshot: ConsolidationSnapshot, status: str) -> None:
    """A failed/invalid/stale attempt consumes pacing, never the successful watermark."""
    async with get_db_context() as db:
        await db.execute(
            update(User)
            .where(User.id == user_id, User.journal_consolidation_owner == snapshot.owner)
            .values(
                journal_last_attempt_status=status,
                journal_consolidation_owner=None,
                journal_consolidation_held_until=None,
            )
        )
        await db.commit()


def _fewer(stored: Any, current: Any) -> bool:
    """Whether a source reads fewer rows than it did: something left it, or aged out."""
    if not isinstance(stored, dict) or not isinstance(current, dict):
        return False
    for counted in ("count", "within_age"):
        before, now = stored.get(counted), current.get(counted)
        if isinstance(before, int) and isinstance(now, int) and now < before:
            return True
    related_before, related_now = stored.get("related"), current.get("related")
    if isinstance(related_before, dict) and isinstance(related_now, dict):
        return any(
            _fewer(related_before[table], related_now.get(table)) for table in related_before
        )
    return False


def _presses(stored: Any, current: dict[str, Any]) -> bool:
    """Whether a change in the sources' state is settled at the next pass.

    A rendering setting that changed, a source whose gate moved and a source that reads
    fewer rows — something removed, by the person or by the source's own lifecycle, or
    a row that aged out — must not stay in a portrait for a whole background period.
    What a source GAINED can wait, and so can a row that changed without leaving: the
    state cannot tell a correction from a refinement, and the person's two immediate
    levers (the portrait's feedback, « consolidate now ») bypass the rhythm.

    Args:
        stored: The state the portrait was compiled from.
        current: The state read now.

    Returns:
        True when the difference presses; False when the sources only gained matter.
    """
    if not isinstance(stored, dict) or stored.keys() != current.keys():
        return True
    for key, now in current.items():
        before = stored[key]
        if key == "_rendering":
            if before != now:
                return True
            continue
        if not isinstance(before, dict) or before.get("allowed") != now.get("allowed"):
            return True
        if _fewer(before, now):
            return True
    return False


def _background_due(user: User) -> bool:
    """Whether background matter may be paid for again: the period went by since a success."""
    last = user.journal_last_consolidated_at
    return last is None or datetime.now(UTC) - last >= timedelta(
        hours=settings.journal_consolidation_background_hours
    )


async def consolidation_needed(db: AsyncSession, user: User) -> bool:
    """Filter candidates without model calls; deletion and gate changes count.

    Two rhythms (ADR-343 amendment 2026-12-10). A journal that changed, an attempt to
    take again, a portrait still owed, a setting, a gate or an erasure are settled at
    the next pass. BACKGROUND matter — what a portrait source gained, what was said
    since the last consolidation — is paid for once in the published period.
    """
    fresh = await db.scalar(
        select(User).where(User.id == user.id).execution_options(populate_existing=True)
    )
    if fresh is None:
        return False
    user = fresh
    if user.journal_last_attempt_status in (
        "sources_unavailable",
        "failed",
        "invalid_output",
        "stale",
    ):
        return True
    if user.journal_consolidated_revision != user.journal_revision:
        return True
    provenance = user.journal_portrait_sources
    if not isinstance(provenance, dict):
        return True
    if provenance.get("portrait_pending") is True:
        return True
    stored = provenance.get("source_state")
    current = await portrait_source_state(db, user)
    if stored != current and _presses(stored, current):
        return True
    gained = stored != current or (
        user.journal_consolidation_with_history
        and await said_since(db, user.id, since=user.journal_last_consolidated_at)
    )
    return bool(gained) and _background_due(user)
