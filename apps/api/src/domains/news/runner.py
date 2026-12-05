"""One durable unit per service pass; publication and native billing close independently."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import exists, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_SETTLE_CANCEL_ATTEMPTS, NEWS_SPEND_LOCK_SCOPE
from src.core.exceptions import AuthorizationError, BaseAPIException
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.chat.tracking_batch import UsageBatch
from src.domains.news.admission import NewsAdmission
from src.domains.news.ai.eligibility import assist_evidence_is_current
from src.domains.news.call_receipts import NewsCallReceipts
from src.domains.news.errors import NewsError
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import (
    NewsCallPermit,
    NewsCallState,
    NewsJobClaim,
    NewsJobState,
    NewsUnit,
    NewsWorkClass,
)
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.retries import (
    NewsCallCancelledBeforeStart,
    NewsCallNotSent,
    NewsProviderBackpressure,
    close_unsent_attempt,
)
from src.domains.news.work_policy import work_allowed
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock
from src.infrastructure.database.session import get_db_context
from src.infrastructure.utils.request_outcome import never_reached_the_server
from src.infrastructure.utils.retry import retry_async

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class NewsCallResult:
    """One native usage capture and schema-validated output; None denotes a paid refusal."""

    usage: UsageBatch
    result: str | None
    usage_complete: bool = True
    cancelled: bool = False


NewsInvoker = Callable[[NewsCallPermit, NewsUnit, LLMAgentConfig], Awaitable[NewsCallResult]]
NewsReconciler = Callable[[UUID], Awaitable[bool]]


async def _prepare(
    claim: NewsJobClaim, *, now: datetime
) -> tuple[NewsCallPermit, NewsUnit, LLMAgentConfig] | None:
    """Commit the dispatch mark before leaving the database context."""
    async with get_db_context() as db:
        jobs = NewsJobsRepository(db)
        # A stale caller does not even open the encrypted plan again.
        if await jobs.claimed(claim) is None:
            return None
        plan = await jobs.read_plan(claim.user_id, claim.job_id)
        identity = await db.scalar(
            select(NewsJobCall.id)
            .where(NewsJobCall.job_id == claim.job_id, NewsJobCall.state == NewsCallState.RESERVED)
            .order_by(NewsJobCall.ordinal)
            .limit(1)
        )
    if identity is None:
        return None
    if plan.config is None:
        raise ValueError("news_dispatch_requires_model")
    async with get_db_context() as db:
        permit = await NewsAdmission(db).mark_call_dispatched(claim, identity, now=now)
    return permit, plan.units[permit.ordinal], plan.config


async def _receive(claim: NewsJobClaim, permit: NewsCallPermit, result: NewsCallResult) -> None:
    """The output and financial receipt commit together; erased owners still owe their invoice."""
    async with get_db_context() as db:
        await hold_owner_lock(db, NEWS_SPEND_LOCK_SCOPE, INSTANCE_OWNER)
        if result.result is not None:
            try:
                await NewsJobsRepository(db).store_result(claim, permit.ordinal, result.result)
            except AuthorizationError:
                logger.info("news_publication_owner_gone", call_id=str(permit.call_id))
        await NewsCallReceipts(db).receive(
            permit.call_id, result.usage, complete=result.usage_complete
        )


async def _assist_current(db: AsyncSession, claim: NewsJobClaim, work_class: NewsWorkClass) -> bool:
    """A paid answer only publishes while its admitted evidence still belongs to this act."""
    plan = await NewsJobsRepository(db).read_plan(claim.user_id, claim.job_id)
    for unit in plan.units:
        if unit.assist is not None and not await assist_evidence_is_current(
            db, claim.user_id, unit.assist, automatic=work_class != NewsWorkClass.INTERACTIVE
        ):
            return False
    return True


async def _finish(claim: NewsJobClaim, *, succeeded: bool, now: datetime) -> bool:
    try:
        async with get_db_context() as db:
            jobs = NewsJobsRepository(db)
            job = await jobs.owned(claim.user_id, claim.job_id)
            values = await jobs.read_results(claim.user_id, claim.job_id)
            outcome = NewsJobState.FAILED
            if not await work_allowed(
                db, claim.user_id, job.operation, job.work_class
            ) or not await _assist_current(db, claim, job.work_class):
                outcome = NewsJobState.CANCELLED
            elif succeeded:
                if all(value is not None for value in values):
                    outcome = NewsJobState.SUCCEEDED
                elif await db.scalar(
                    select(
                        exists().where(
                            NewsJobCall.job_id == claim.job_id,
                            NewsJobCall.state == NewsCallState.RESERVED,
                        )
                    )
                ):
                    outcome = NewsJobState.QUEUED
            return await jobs.settle_job(claim, outcome, now=now)
    except AuthorizationError:
        return False
    except BaseAPIException as error:
        if error.status_code != 404:
            raise
        return False


async def _unknown(claim: NewsJobClaim, permit: NewsCallPermit, *, now: datetime) -> None:
    # Finance first, independent of the job/account still existing. No TTL calls this door.
    async with get_db_context() as db:
        await NewsCallReceipts(db).mark_unknown(permit.call_id)
    try:
        async with get_db_context() as db:
            await NewsJobsRepository(db).settle_job(claim, NewsJobState.UNCERTAIN, now=now)
    except AuthorizationError:
        logger.info("news_uncertain_owner_gone", call_id=str(permit.call_id))


async def _close_preflight_refusal(
    claim: NewsJobClaim, error: BaseAPIException, *, now: datetime
) -> None:
    """Capacity waits retain their unsent plan; other explicit refusals release it."""
    busy = isinstance(error.detail, dict) and error.detail.get("error_code") == NewsError.BUSY.value
    try:
        async with get_db_context() as db:
            jobs = NewsJobsRepository(db)
            outcome = NewsJobState.QUEUED if busy else NewsJobState.FAILED
            if await jobs.settle_job(claim, outcome, now=now) and busy:
                row = await jobs.owned(claim.user_id, claim.job_id)
                cadence = (
                    await NewsPreferencesService(db).read_preferences(claim.user_id)
                ).sweep_seconds
                row.due_at = now + timedelta(seconds=cadence)
    except AuthorizationError:
        return


async def _accept_result(
    claim: NewsJobClaim, permit: NewsCallPermit, result: NewsCallResult
) -> None:
    """Retry only the SAME frozen receipt across a lost commit acknowledgment.

    This retry has no path to a provider. The native batch ID and the write-once
    output make both pre-commit rollback and post-commit disconnection idempotent.
    """

    async def write() -> None:
        await retry_async(
            lambda: _receive(claim, permit, result),
            max_retries=NEWS_SETTLE_CANCEL_ATTEMPTS,
            retryable_exceptions=(DBAPIError, ConnectionError, TimeoutError),
            operation_name="news_receipt_accept",
        )

    if await write_through_cancellation(
        write, attempts=NEWS_SETTLE_CANCEL_ATTEMPTS, label="news_receipt_accept"
    ):
        raise asyncio.CancelledError


async def _close_model_failure(
    claim: NewsJobClaim, permit: NewsCallPermit, error: BaseException, *, now: datetime
) -> bool:
    """Classify ONLY provider/local-preflight failures, never an accounting failure.

    A run stopped before its call began is released like any unsent attempt and waits for
    another one: nothing refused it. Its books closed, it stays a cancellation.

    Raises:
        asyncio.CancelledError: The run was stopped, before its call or during this write.
    """
    not_sent = isinstance(error, NewsCallNotSent) or never_reached_the_server(error)
    stopped = isinstance(error, NewsCallCancelledBeforeStart)

    async def close() -> None:
        if not_sent:
            await close_unsent_attempt(
                claim,
                permit.call_id,
                retryable=stopped
                or isinstance(error, NewsProviderBackpressure)
                or not isinstance(error, NewsCallNotSent),
                retry_after=(
                    error.retry_after if isinstance(error, NewsProviderBackpressure) else None
                ),
                now=now,
            )
        else:
            await _unknown(claim, permit, now=now)

    interrupted = await write_through_cancellation(
        close, attempts=NEWS_SETTLE_CANCEL_ATTEMPTS, label="news_call_failure"
    )
    if interrupted or stopped:
        raise asyncio.CancelledError
    return not_sent


async def run_news_unit(
    claim: NewsJobClaim, *, invoke: NewsInvoker, reconcile: NewsReconciler, now: datetime
) -> bool:
    """Serve exactly one model unit, yielding the account to the round robin afterwards.

    The operation-specific native adapter owns schema validation, single-attempt SDK
    execution and its one usage capture. Infrastructure supplies the native receipt
    reconciler, avoiding a domain-to-scheduler import. Neither recovery door invokes
    the adapter. An exception after the committed mark is conservatively uncertain.
    """
    try:
        prepared = await _prepare(claim, now=now)
    except BaseAPIException as error:
        await _close_preflight_refusal(claim, error, now=now)
        return False
    if prepared is None:
        try:
            return await _finish(claim, succeeded=True, now=now)
        except BaseAPIException:
            return False
    permit, unit, config = prepared
    try:
        result = await invoke(permit, unit, config)
    except BaseException as error:
        if await _close_model_failure(claim, permit, error, now=now):
            return False
        raise
    await _accept_result(claim, permit, result)
    if not result.usage_complete:

        async def close_partial() -> None:
            await _unknown(claim, permit, now=now)
            await reconcile(permit.call_id)

        cancelled = await write_through_cancellation(
            close_partial,
            attempts=NEWS_SETTLE_CANCEL_ATTEMPTS,
            label="news_partial_receipt",
        )
        if result.cancelled or cancelled:
            raise asyncio.CancelledError
        return False
    # A failed ledger write leaves received facts AND output available for the native
    # recovery sweep. The current RUNNING claim becomes safely resumable once applied.
    reconciled = await reconcile(permit.call_id)
    finished = reconciled and await _finish(claim, succeeded=result.result is not None, now=now)
    # A run cancelled while its call came back stays cancelled, whatever its books said.
    if result.cancelled:
        raise asyncio.CancelledError
    return finished
