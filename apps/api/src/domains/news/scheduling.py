"""Database round robin: one ready job per account, interactive units first within an account."""

from datetime import datetime, timedelta

from sqlalchemy import case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.config import settings
from src.core.constants import NEWS_SPEND_LOCK_SCOPE
from src.domains.news.access import news_enabled
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsCallState, NewsJobClaim, NewsJobState, NewsWorkClass
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.users.models import User
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock


async def claim_due_jobs(
    db: AsyncSession, *, now: datetime, limit: int
) -> tuple[NewsJobClaim, ...]:
    """Claim bounded work under one instance lock; each call retains its own account fence.

    ``limit`` bounds the INSTANCE, not the pass: jobs other passes hold (running, claim
    still fresh) take their places first. Passes may overlap (a pass waits for its own
    calls, never for another's, ADR-402 amendment 2026-12-26), and this count, read under
    the same lock as the claim, keeps the model calls in flight within the setting.

    Args:
        db: Caller transaction; commit before any model or other external work.
        now: Aware scheduling instant.
        limit: Maximum jobs running at once across the instance.

    Returns:
        Committed-intent claims, ordered by the last service of each account and then ID.
    """
    if limit <= 0 or not await news_enabled(db):
        return ()
    if now.tzinfo is None:
        raise ValueError("news_aware_instant_required")
    await hold_owner_lock(db, NEWS_SPEND_LOCK_SCOPE, INSTANCE_OWNER)
    fresh_claim = NewsJob.claimed_at > now - timedelta(seconds=settings.news_claim_seconds)
    held = await db.scalar(
        select(func.count())
        .select_from(NewsJob)
        .where(NewsJob.state == NewsJobState.RUNNING, fresh_claim)
    )
    limit -= int(held or 0)
    if limit <= 0:
        return ()
    busy_job = aliased(NewsJob)
    busy_owner = exists().where(
        busy_job.user_id == NewsJob.user_id,
        busy_job.state == NewsJobState.RUNNING,
        busy_job.claimed_at > now - timedelta(seconds=settings.news_claim_seconds),
    )
    sent = exists().where(
        NewsJobCall.user_id == NewsJob.user_id, NewsJobCall.state == NewsCallState.DISPATCHED
    )
    uncertain = exists().where(
        NewsJobCall.job_id == NewsJob.id,
        NewsJobCall.state.in_(
            (NewsCallState.DISPATCHED, NewsCallState.RECEIVED, NewsCallState.UNKNOWN)
        ),
    )
    eligible = or_(
        NewsJob.state == NewsJobState.QUEUED,
        (NewsJob.state == NewsJobState.RUNNING)
        & (NewsJob.claimed_at <= now - timedelta(seconds=settings.news_claim_seconds)),
    )
    ranked = (
        select(
            NewsJob.id,
            NewsJob.user_id,
            func.row_number()
            .over(
                partition_by=NewsJob.user_id,
                order_by=(
                    case((NewsJob.work_class == NewsWorkClass.INTERACTIVE, 0), else_=1),
                    NewsJob.due_at,
                    NewsJob.id,
                ),
            )
            .label("position"),
        )
        .join(User, User.id == NewsJob.user_id)
        .where(
            NewsJob.canonical_id.is_(None),
            NewsJob.due_at <= now,
            eligible,
            ~busy_owner,
            ~sent,
            ~uncertain,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
        .subquery()
    )
    served = (
        select(NewsJob.user_id, func.max(NewsJob.last_served_at).label("served_at"))
        .where(NewsJob.canonical_id.is_(None))
        .group_by(NewsJob.user_id)
        .subquery()
    )
    identities = tuple(
        (
            await db.scalars(
                select(ranked.c.id)
                .join(served, served.c.user_id == ranked.c.user_id)
                .where(ranked.c.position == 1)
                .order_by(served.c.served_at.asc().nullsfirst(), ranked.c.user_id)
                .limit(limit)
            )
        ).all()
    )
    repository = NewsJobsRepository(db)
    claims: list[NewsJobClaim] = []
    for identity in identities:
        claim = await repository.claim_job(identity, now=now)
        if claim is not None:
            claims.append(claim)
    return tuple(claims)
