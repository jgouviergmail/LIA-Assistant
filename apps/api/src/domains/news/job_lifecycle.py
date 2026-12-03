"""Finite maintenance for closed financial receipts; unknown provider outcomes never expire.

A dispatched call its executor left is not an unknown outcome yet: it is said one here, at
the deadline the call declared, so that nothing waits behind a request nobody follows.
"""

from datetime import datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import delete, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_DB_BATCH_ROWS, NEWS_SPEND_LOCK_SCOPE
from src.domains.news.events import arm_news_changed
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsCallState, NewsJobState
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.ownership import lock_news_retention
from src.domains.news.retention import owner_retention_days, retention_cutoff
from src.domains.news.translation.models import NewsTranslation
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock

logger = structlog.get_logger(__name__)

_TERMINAL = (
    NewsJobState.SUCCEEDED,
    NewsJobState.FAILED,
    NewsJobState.CANCELLED,
    NewsJobState.UNCERTAIN,
)


async def expire_job_content(db: AsyncSession, *, now: datetime) -> int:
    """Erase old terminal words, keeping identity and money independently.

    A projection still using this plan retains its source snapshot (including
    saved copies). Unknown calls keep a wordless idempotency tombstone, never a
    fresh permission to dispatch. Active work and crash recovery are untouched.
    """
    if now.tzinfo is None:
        raise ValueError("news_aware_instant_required")
    await lock_news_retention(db)
    rows = tuple(
        (
            await db.scalars(
                select(NewsJob.id)
                .where(
                    NewsJob.canonical_id.is_(None),
                    NewsJob.plan_encrypted.is_not(None),
                    NewsJob.state.in_(_TERMINAL),
                    NewsJob.updated_at
                    <= retention_cutoff(owner_retention_days(NewsJob.user_id), now=now),
                    ~exists().where(NewsTranslation.job_id == NewsJob.id),
                )
                .order_by(NewsJob.updated_at, NewsJob.id)
                .limit(NEWS_DB_BATCH_ROWS)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    if rows:
        owners = await db.scalars(
            update(NewsJob)
            .where(NewsJob.id.in_(rows))
            .values(plan_encrypted=None, results_encrypted=None, updated_at=now)
            .returning(NewsJob.user_id)
        )
        for owner in set(owners):
            arm_news_changed(db, owner)
    return len(rows)


async def purge_job_tombstones(db: AsyncSession, *, now: datetime) -> int:
    """Remove expired settled jobs; unknown outcomes keep wordless identities indefinitely.

    Content expiry already enforced the account's history horizon. Keeping a
    successful wordless canonical job beyond it would block a fresh explicit
    request for still-available saved evidence. Only outstanding debt needs a
    longer idempotency record. Native invoices remain in their own ledger.
    """
    if now.tzinfo is None:
        raise ValueError("news_aware_instant_required")
    rows = tuple(
        (
            await db.scalars(
                select(NewsJob.id)
                .where(
                    NewsJob.canonical_id.is_(None),
                    NewsJob.plan_encrypted.is_(None),
                    NewsJob.state.in_(_TERMINAL),
                    ~exists().where(NewsTranslation.job_id == NewsJob.id),
                    ~exists().where(
                        NewsJobCall.job_id == NewsJob.id, NewsJobCall.settled_at.is_(None)
                    ),
                )
                .order_by(NewsJob.updated_at, NewsJob.id)
                .limit(NEWS_DB_BATCH_ROWS)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    if rows:
        await db.execute(delete(NewsJob).where(NewsJob.id.in_(rows)))
    return len(rows)


async def close_lost_dispatches(
    db: AsyncSession, *, now: datetime
) -> tuple[tuple[UUID, UUID], ...]:
    """Say « unknown » where a dispatched call outlived the deadline it declared.

    The executor closes its call when the request's own clock ends, at the latest. A call
    still dispatched past that instant and the settlement margin has no executor left: a
    worker killed by a reload, a deploy or the kernel, or closing writes that never landed.
    It used to stay dispatched for ever: its account's whole work waited behind it and it
    held one place of the instance's concurrency.

    What the executor would have written is written here, and nothing more: the money stays
    held, a late receipt still wins, the job becomes uncertain and is never sent again. The
    person is offered the explicit new act, as after any unknown outcome.

    Args:
        db: The caller's short transaction; it commits before any publication.
        now: The sweep's aware instant.

    Returns:
        The account and the job of every job closed, for the caller to publish and file. A
        call whose job was erased closes alone and returns nothing.
    """
    if now.tzinfo is None:
        raise ValueError("news_aware_instant_required")
    lost = (NewsJobCall.state == NewsCallState.DISPATCHED) & (
        NewsJobCall.dispatch_deadline_at <= now
    )
    # The usual pass finds nothing: it takes no lock for that.
    if await db.scalar(select(NewsJobCall.id).where(lost).limit(1)) is None:
        return ()
    await hold_owner_lock(db, NEWS_SPEND_LOCK_SCOPE, INSTANCE_OWNER)
    calls = (
        await db.scalars(
            select(NewsJobCall)
            .where(lost)
            .order_by(NewsJobCall.dispatch_deadline_at, NewsJobCall.id)
            .limit(NEWS_DB_BATCH_ROWS)
            .with_for_update(skip_locked=True)
        )
    ).all()
    jobs = NewsJobsRepository(db)
    closed: list[tuple[UUID, UUID]] = []
    for call in calls:
        # Finance first, whether or not the job and its account still exist.
        call.state = NewsCallState.UNKNOWN
        if call.job_id is None:
            continue
        owner = await jobs.close_lost(call.job_id, now=now)
        if owner is not None:
            closed.append((owner, call.job_id))
    await db.flush()
    if calls:
        logger.warning("news_lost_dispatch_closed", call_count=len(calls), job_count=len(closed))
    return tuple(closed)


async def release_unsent_orphans(db: AsyncSession, *, now: datetime) -> int:
    """The committed dispatch mark proves these removed jobs never sent a call."""
    await hold_owner_lock(db, NEWS_SPEND_LOCK_SCOPE, INSTANCE_OWNER)
    identities = tuple(
        (
            await db.scalars(
                select(NewsJobCall.id)
                .where(
                    NewsJobCall.job_id.is_(None),
                    NewsJobCall.state == NewsCallState.RESERVED,
                )
                .order_by(NewsJobCall.id)
                .limit(NEWS_DB_BATCH_ROWS)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    if identities:
        await db.execute(
            update(NewsJobCall)
            .where(NewsJobCall.id.in_(identities))
            .values(state=NewsCallState.RELEASED, settled_at=now)
        )
    return len(identities)


async def purge_closed_calls(db: AsyncSession, *, now: datetime) -> int:
    """Only explicitly closed calls past their operational horizon can leave this table."""
    if now.tzinfo is None:
        raise ValueError("news_aware_instant_required")
    cutoff = now - timedelta(days=settings.news_receipt_retention_days)
    identities = tuple(
        (
            await db.scalars(
                select(NewsJobCall.id)
                .where(
                    NewsJobCall.state.in_((NewsCallState.APPLIED, NewsCallState.RELEASED)),
                    NewsJobCall.settled_at <= cutoff,
                    NewsJobCall.job_id.is_(None),
                )
                .order_by(NewsJobCall.id)
                .limit(NEWS_DB_BATCH_ROWS)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    if identities:
        await db.execute(delete(NewsJobCall).where(NewsJobCall.id.in_(identities)))
    return len(identities)
