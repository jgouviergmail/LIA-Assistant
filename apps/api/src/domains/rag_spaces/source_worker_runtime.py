"""Owned renewal brackets slow source calls on independent SQL sessions."""

import asyncio
from collections.abc import Awaitable, Callable
from functools import partial
from typing import TypeVar
from uuid import UUID

import structlog

from src.core.config import settings
from src.domains.rag_spaces.jobs_repository import (
    DRIVE_SOURCE_TABLE,
    MAIL_SOURCE_TABLE,
    RAGJobsRepository,
    source_table,
)
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    SourceWorkerLease,
    current_source_worker,
    require_source_worker,
    source_worker_scope,
)
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context

T = TypeVar("T")
logger = structlog.get_logger(__name__)


async def run_native_source_worker(scope: SourceWorkerLease) -> None:
    """The native launcher carries the original unique claim into Source workers."""
    if scope.kind == "drive":
        from src.domains.rag_spaces.drive_sync import sync_folder_background

        work = partial(sync_folder_background, scope.space_id, scope.source_id, scope.actor_id)
    else:
        from src.domains.rag_spaces.mail_sync import sync_label_background

        work = partial(sync_label_background, scope.source_id, scope.actor_id)
    await run_source_worker(scope, work)


async def run_source_worker(scope: SourceWorkerLease, factory: Callable[[], Awaitable[T]]) -> T:
    """Enter the caller's claim, verify it before work, and always restore context."""
    with source_worker_scope(scope):
        await _renew_owned_scope()
        return await factory()


async def process_source_batch(
    source_id: UUID, *, table: str, factory: Callable[[], Awaitable[T]]
) -> T:
    """The whole batch is renewed only for the source its caller actually owns."""
    scope = current_source_worker()
    kind = "drive" if source_table(table) == DRIVE_SOURCE_TABLE else "mail"
    if scope is None or scope.source_id != source_id or scope.kind != kind:
        raise SourceLeaseLost("Document batch requires its source execution identity")
    return await source_worker_external(factory)


def _heartbeat_interval() -> float:
    return settings.rag_job_heartbeat_interval_seconds


async def renew_source() -> None:
    scope = current_source_worker()
    if scope is None:
        return
    async with get_db_context() as db:
        await require_source_worker(db)
        renewed = await RAGJobsRepository(db).heartbeat_source(
            scope.source_id,
            settings.rag_job_lease_ttl_seconds,
            table=DRIVE_SOURCE_TABLE if scope.kind == "drive" else MAIL_SOURCE_TABLE,
            worker_id=scope.worker_id,
        )
        if not renewed:
            raise SourceLeaseLost("Native source renewal refused")


async def _renew_owned_scope(renewal: Callable[[], Awaitable[None]] | None = None) -> None:
    """The initial admission and periodic renewal share one bounded refusal policy."""
    scope = current_source_worker()
    facts = {
        "source_id": str(scope.source_id) if scope is not None else None,
        "source_kind": scope.kind if scope is not None else "document",
    }
    try:
        interval = _heartbeat_interval()
        # The renewal's wait must fit inside the remaining lease, even when
        # the configured cadence approaches its TTL.
        async with asyncio.timeout(min(interval, settings.rag_job_lease_ttl_seconds - interval)):
            await renew_source()
            if renewal is not None:
                await renewal()
    except SourceLeaseLost:
        logger.warning("rag_source_lease_renewal_refused", **facts)
        raise
    except Exception as error:
        logger.warning("rag_source_lease_renewal_failed", error_type=type(error).__name__, **facts)
        raise SourceLeaseLost("Source or document renewal could not be confirmed") from error


async def source_worker_external(
    factory: Callable[[], Awaitable[T]], *, renewal: Callable[[], Awaitable[None]] | None = None
) -> T:
    """No source transaction is held while a provider/extractor/embedder runs.

    Renewal failure cancels and joins the external operation. Cancellation
    joins both tasks; no background renewal can outlive its scope.
    """
    if current_source_worker() is None and renewal is None:
        return await factory()
    await _renew_owned_scope(renewal)

    async def monitor() -> None:
        while True:
            await asyncio.sleep(_heartbeat_interval())
            await _renew_owned_scope(renewal)

    async def call() -> T:
        return await factory()

    operation = asyncio.create_task(call(), name="source-operation")
    renewal_task = asyncio.create_task(monitor(), name="source-renewal")

    async def join() -> None:
        await asyncio.gather(operation, renewal_task, return_exceptions=True)

    try:
        done, _ = await asyncio.wait((operation, renewal_task), return_when=asyncio.FIRST_COMPLETED)
        if renewal_task in done:
            await renewal_task
            raise SourceLeaseLost("Native source renewal stopped")
        return await operation
    finally:
        operation.cancel()
        renewal_task.cancel()
        await finish_owned_task(asyncio.create_task(join()))
