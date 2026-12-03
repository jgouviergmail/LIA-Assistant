"""Durable command identities and fenced publication, independent of financial settlement."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.budget import lock_news_spend
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import (
    NewsCallPlan,
    NewsCallState,
    NewsJobClaim,
    NewsJobReceipt,
    NewsJobRequest,
    NewsJobState,
    NewsUnitResults,
)


class NewsJobsRepository(BaseRepository[NewsJob]):
    """Only committed claims may cross a network boundary; an expiry is not a provider verdict."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsJob)

    async def owned(self, owner: UUID, identity: UUID) -> NewsJob:
        """Resolve one owned row without exposing another person's job existence."""
        row = await self.db.get(NewsJob, identity, populate_existing=True)
        if row is None:
            refuse(NewsError.NOT_FOUND, 404)
        check_resource_ownership_by_user_id(row, owner, "news_job", hide_existence=True)
        if row.canonical_id is not None:
            canonical = await self.db.get(NewsJob, row.canonical_id, populate_existing=True)
            if (
                canonical is None
                or canonical.user_id != owner
                or canonical.canonical_id is not None
            ):
                refuse(NewsError.CONFLICT, 409)
            return canonical
        return row

    async def receipt(self, row: NewsJob) -> NewsJobReceipt:
        """Return exact outstanding reservations, in immutable call order."""
        calls = (
            await self.db.scalars(
                select(NewsJobCall)
                .where(NewsJobCall.job_id == row.id)
                .order_by(NewsJobCall.ordinal, NewsJobCall.attempt)
            )
        ).all()
        held = sum(
            (
                call.reserved_eur
                for call in calls
                if call.state not in (NewsCallState.APPLIED, NewsCallState.RELEASED)
            ),
            Decimal(0),
        )
        return NewsJobReceipt(row.id, row.state, tuple(call.id for call in calls), held)

    async def existing_command(self, owner: UUID, request: NewsJobRequest) -> NewsJob | None:
        """Every joined command binds its own immutable identity; model overrides are excluded."""
        row = await self.db.scalar(
            select(NewsJob).where(
                NewsJob.user_id == owner, NewsJob.command_id == request.command_id
            )
        )
        if row is None:
            return None
        if (
            row.operation != request.operation
            or row.operation_key != request.identity
            or row.work_class != request.work_class
            or row.replaces_job_id != request.replaces_job_id
        ):
            refuse(NewsError.CONFLICT, 409)
        return await self.owned(owner, row.id)

    async def read_plan(self, owner: UUID, identity: UUID) -> NewsCallPlan:
        """Read the winning configuration, never the administrator's later override."""
        row = await self.owned(owner, identity)
        if row.plan_encrypted is None:
            refuse(NewsError.NOT_FOUND, 404)
        return NewsCallPlan.model_validate_json(decrypt_data(row.plan_encrypted))

    async def claim_job(self, identity: UUID, *, now: datetime) -> NewsJobClaim | None:
        """Take queued or certainly-unsent expired work; sent work is never age-reclaimed."""
        if not settings.news_enabled:
            return None
        owner = await self.db.scalar(select(NewsJob.user_id).where(NewsJob.id == identity))
        if owner is None:
            return None
        await lock_news_spend(self.db, owner)
        row = await self.db.scalar(
            select(NewsJob)
            .where(NewsJob.id == identity)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None or row.canonical_id is not None or row.due_at > now:
            return None
        sent = await self.db.scalar(
            select(
                exists().where(
                    NewsJobCall.job_id == identity,
                    NewsJobCall.state.in_(
                        (NewsCallState.DISPATCHED, NewsCallState.RECEIVED, NewsCallState.UNKNOWN)
                    ),
                )
            )
        )
        expired = (
            row.claimed_at is not None
            and row.claimed_at + timedelta(seconds=settings.news_claim_seconds) <= now
        )
        eligible = row.state == NewsJobState.QUEUED or (
            row.state == NewsJobState.RUNNING and expired
        )
        if not eligible or sent:
            return None
        row.token = uuid4()
        row.fence += 1
        row.claimed_at = now
        row.last_served_at = now
        row.state = NewsJobState.RUNNING
        await self.db.flush()
        return NewsJobClaim(row.id, owner, row.token, row.fence)

    async def read_results(self, owner: UUID, identity: UUID) -> tuple[str | None, ...]:
        """Read exact unit coverage, without executing any missing work."""
        row = await self.owned(owner, identity)
        length = len((await self.read_plan(owner, identity)).units)
        if row.results_encrypted is not None:
            values = NewsUnitResults.model_validate_json(decrypt_data(row.results_encrypted)).values
            if len(values) != length:
                refuse(NewsError.CONFLICT, 409)
            return values
        return (None,) * length

    async def store_result(self, claim: NewsJobClaim, ordinal: int, result: str) -> bool:
        """Write once under current ownership; the native receipt is accepted in the same transaction."""
        await lock_news_spend(self.db, claim.user_id)
        row = await self.claimed(claim)
        if row is None:
            return False
        values = list(await self.read_results(claim.user_id, claim.job_id))
        if not 0 <= ordinal < len(values) or (
            values[ordinal] is not None and values[ordinal] != result
        ):
            refuse(NewsError.CONFLICT, 409)
        values[ordinal] = result
        row.results_encrypted = encrypt_data(
            NewsUnitResults(values=tuple(values)).model_dump_json()
        )
        await self.db.flush()
        return True

    async def claimed(self, claim: NewsJobClaim) -> NewsJob | None:
        """Lock the publication fence without granting any financial authority."""
        row: NewsJob | None = await self.db.scalar(
            select(NewsJob)
            .where(
                NewsJob.id == claim.job_id,
                NewsJob.user_id == claim.user_id,
                NewsJob.token == claim.token,
                NewsJob.fence == claim.fence,
                NewsJob.state == NewsJobState.RUNNING,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return row

    async def settle_job(
        self, claim: NewsJobClaim, outcome: NewsJobState, *, now: datetime
    ) -> bool:
        """Close publication explicitly; only certainly-unsent units release their reservations."""
        if outcome not in (
            NewsJobState.SUCCEEDED,
            NewsJobState.FAILED,
            NewsJobState.CANCELLED,
            NewsJobState.UNCERTAIN,
            NewsJobState.QUEUED,
        ):
            raise ValueError("news_invalid_settlement")
        await lock_news_spend(self.db, claim.user_id)
        row = await self.claimed(claim)
        if row is None:
            return False
        calls = (
            await self.db.scalars(
                select(NewsJobCall).where(NewsJobCall.job_id == row.id).with_for_update()
            )
        ).all()
        if outcome == NewsJobState.SUCCEEDED:
            values = await self.read_results(claim.user_id, claim.job_id)
            applied = {call.ordinal for call in calls if call.state == NewsCallState.APPLIED}
            if applied != set(range(len(values))) or any(value is None for value in values):
                refuse(NewsError.CONFLICT, 409)
        if outcome == NewsJobState.QUEUED and any(
            call.state in (NewsCallState.DISPATCHED, NewsCallState.UNKNOWN, NewsCallState.RECEIVED)
            for call in calls
        ):
            refuse(NewsError.CONFLICT, 409)
        await self._close(row, calls, outcome, now=now)
        return True

    async def close_lost(self, identity: UUID, *, now: datetime) -> UUID | None:
        """Say « uncertain » for a running job whose dispatched call lost its executor.

        The caller proved the loss from the call's own declared deadline. What the executor
        would have written is written in its place: the sent unit unknown, the unsent ones
        released, the claim cleared. Nothing returns to the queue, so nothing is sent again.
        An executor that outlived its deadline then finds no claim to publish under; its
        receipt still reaches the call, which is billed exactly.

        Args:
            identity: The job the lost call belongs to.
            now: The sweep's aware instant.

        Returns:
            The job's account when it was closed; None when it was no longer running.
        """
        owner: UUID | None = await self.db.scalar(
            select(NewsJob.user_id).where(NewsJob.id == identity)
        )
        if owner is None:
            return None
        await lock_news_spend(self.db, owner)
        row: NewsJob | None = await self.db.scalar(
            select(NewsJob)
            .where(NewsJob.id == identity, NewsJob.state == NewsJobState.RUNNING)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            return None
        calls = (
            await self.db.scalars(
                select(NewsJobCall).where(NewsJobCall.job_id == row.id).with_for_update()
            )
        ).all()
        await self._close(row, calls, NewsJobState.UNCERTAIN, now=now)
        return owner

    async def _close(
        self, row: NewsJob, calls: Sequence[NewsJobCall], outcome: NewsJobState, *, now: datetime
    ) -> None:
        """Write a locked job's outcome and drop its claim; the caller holds the spend fence."""
        if outcome != NewsJobState.QUEUED:
            self._close_remaining(calls, now=now)
        row.state, row.token, row.claimed_at = outcome, None, None
        row.due_at = now
        await self.db.flush()
        if outcome != NewsJobState.QUEUED:
            arm_news_changed(self.db, row.user_id)

    @staticmethod
    def _close_remaining(calls: Sequence[NewsJobCall], *, now: datetime) -> None:
        """Publication termination releases unsent work only; sent debt remains outstanding."""
        for call in calls:
            if call.state == NewsCallState.RESERVED:
                call.state, call.settled_at = NewsCallState.RELEASED, now
            elif call.state == NewsCallState.DISPATCHED:
                call.state = NewsCallState.UNKNOWN
