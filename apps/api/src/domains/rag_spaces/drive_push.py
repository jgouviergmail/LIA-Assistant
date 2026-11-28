"""A Drive push notification turned into targeted reindexations (ADR-261 P2, ADR-304).

One wake of the push sweep reads the account's Drive changes feed from the
channel's token, keeps what falls under a linked TREE (``drive_changes``),
hands each touched source its window, and moves the token past what was
handed over. What production measured on 2026-09-22 set the shape, one rule
per finding:

- **The channel's token is the only authority.** A queued wake used to carry
  the token read when the notification arrived — during the PREVIOUS drain —
  so every drain replayed the one before it (935 then 1 328 seconds, the same
  26 522 changes read twice).
- **Nothing is held while Google answers.** The plan is read in a short
  session of its own and the client writes through a
  ``DetachedConnectorService``: the drain used to pin a PostgreSQL transaction
  (``idle in transaction`` on ``webhook_channels``) for its whole length.
- **The drain is bounded and keeps its place** (``DrainBounds``): a longer
  feed moves the token as far as it read, re-queues its wake and continues on
  the next sweep. After ``RAG_DRIVE_PUSH_MAX_CONSECUTIVE_TRUNCATIONS``
  truncated wakes in a row it stops replaying: the feed is rebased on its
  current start token and the linked trees are re-synchronised in full — a
  backlog a full synchronisation reconciles is never replayed change by change.
  A page Google cannot serve after others were read cuts the drain the same way
  (``interrupted``): the pages read are kept, never thrown away (2026-10-26).
- **The token moves only when every tree took its window.** A tree already
  syncing (a manual synchronisation, or the previous wake's apply still
  running) refuses it; the wake then HOLDS the token and re-queues itself, and
  the next sweep replays the window — idempotent, an unchanged file is
  skipped. Moving the token past a refused window lost it, as the code before
  ADR-304 did.
- **The apply runs under the source's lease, never inside the sweep.**
  Downloads and embeddings take as long as the files they read; the wake takes
  the source's sync lock and hands the window to a task of its own, exactly as
  the manual synchronisation does. A crash mid-apply leaves a lease the reaper
  reclaims with a full synchronisation (audit F001), so the token may move as
  soon as every window is handed over.
- **A wake reads one drive.** The feed is the account's, on the provider the
  notification came from; a folder of the other drive waits (``drive_provider``).
  A feed that forgot its token, as Graph's does, is rebased like a long one.

The restoration of lost originals (ADR-395 §7) applies a window of its own:
the files whose originals were lost, asked of the drive by the id each document
stored (``restore_files``) — a full synchronisation walks a bounded tree and
could never reach one past its bound.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    RAG_DRIVE_MAX_FILES_PER_SYNC,
    RAG_DRIVE_PUSH_TRUNCATIONS_TTL_SECONDS,
    REDIS_KEY_DRIVE_PUSH_TRUNCATIONS_PREFIX,
)
from src.core.exceptions import ConnectorAPIError, ExternalServiceError
from src.domains.connectors.clients.onedrive_changes import ChangesFeedLostError
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from src.domains.push_channels.repository import PushChannelRepository
from src.domains.push_channels.service import DRIVE_WATCH_TARGET
from src.domains.push_channels.wake import enqueue_wake
from src.domains.rag_spaces.consultations import SECTION_DRIVE, space_read
from src.domains.rag_spaces.drive_changes import (
    ChangeRouter,
    ChangesPage,
    DrainBounds,
    SourceRoute,
    TouchedSource,
    iter_change_pages,
)
from src.domains.rag_spaces.drive_ingest import (
    DocumentProcessingArgs,
    IngestResult,
    ingest_drive_file,
    is_supported_drive_file,
    process_queued,
    remove_drive_document,
)
from src.domains.rag_spaces.drive_provider import drive_client_of
from src.domains.rag_spaces.drive_sync import RAGDriveSyncService, sync_folder_background
from src.domains.rag_spaces.jobs_repository import DRIVE_SOURCE_TABLE, RAGJobsRepository
from src.domains.rag_spaces.models import RAGDriveSource, RAGDriveSyncStatus
from src.domains.rag_spaces.repository import RAGDocumentRepository, RAGDriveSourceRepository
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    background_source_lease,
    require_source_worker,
)
from src.domains.rag_spaces.source_worker_runtime import run_source_worker, source_worker_external
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_push_channels import (
    rag_drive_push_drains_total,
    rag_drive_push_reindex_total,
)
from src.infrastructure.observability.series_at_zero import export_at_zero

logger = structlog.get_logger(__name__)

#: What a wake says of one tree once its window is offered.
_REINDEXED = "reindexed"
_LOCKED = "locked"
_NO_LINKED_FOLDER = "no_linked_folder"
_REBASED = "rebased"
_ERROR = "error"

#: How one drain ended: drained, cut by its bounds, cut by a page Google could not
#: serve after others were read, held by a tree still syncing, or rebased.
_DRAINED = "drained"
_TRUNCATED = "truncated"
_INTERRUPTED = "interrupted"
_HELD = "held"
_CUT_ENDS = frozenset({_TRUNCATED, _INTERRUPTED})

#: The two vocabularies the counters carry — every value exported at zero below.
WAKE_OUTCOMES = (_REINDEXED, _LOCKED, _NO_LINKED_FOLDER, _REBASED, _ERROR)
DRAIN_ENDS = (_DRAINED, _TRUNCATED, _INTERRUPTED, _HELD, _REBASED)


def _export_at_zero() -> None:
    """Expose every series from the start, at zero (run at import).

    Measured on 2026-10-26: Prometheus counted 1 failed wake where Loki logged 3 —
    a series' first increase is invisible to ``increase()``, and a panel reads
    « No data » for a healthy 0.
    """
    export_at_zero(rag_drive_push_reindex_total, outcome=WAKE_OUTCOMES)
    export_at_zero(rag_drive_push_drains_total, end=DRAIN_ENDS)


_export_at_zero()


class _FeedUnavailable(Exception):
    """The feed's FIRST page could not be read for want of the provider (nothing read)."""


@dataclass(slots=True)
class _WindowWork:
    """Queued documents and explicit failures survive every incremental reader."""

    queued: list[DocumentProcessingArgs] = field(default_factory=list)
    failed: int = 0

    def add(self, result: IngestResult) -> None:
        if result.outcome == "queued" and result.process_kwargs is not None:
            self.queued.append(result.process_kwargs)
        elif result.outcome == "failed":
            self.failed += 1


@dataclass(frozen=True, slots=True)
class _PushPlan:
    """What one wake needs, read in a session that is closed before the drain.

    Attributes:
        provider: The drive the notification came from.
        channel_id: The Drive channel row.
        token: Where the feed is read from — the channel's own token.
        credentials: The account's credentials for that drive.
        sources: The folders linked on that drive, as routing snapshots.
    """

    provider: str
    channel_id: UUID
    token: str
    credentials: ConnectorCredentials
    sources: tuple[SourceRoute, ...]


@dataclass(frozen=True, slots=True)
class _Handover:
    """What a wake offered, and where the feed resumes if every tree took it.

    Attributes:
        outcomes: One per tree the window reached.
        token: The token to store once no tree refused (a resume point, the
            new baseline, or — on a rebase — the feed's current start).
    """

    outcomes: tuple[str, ...]
    token: str


async def reindex_from_push(user_id: UUID, provider: str) -> str:
    """Turn a drive's change notification into targeted reindexations.

    Args:
        user_id: The channel owner.
        provider: The drive it came from: a push provider, the connector's own word.

    Returns:
        A bounded outcome: ``reindexed`` (a touched tree's window was handed
        to its synchronisation) | ``locked`` (a tree was already syncing: the
        token is held and the wake re-queued) | ``no_linked_folder`` (nothing
        linked, or nothing touched) | ``rebased`` (a streak of truncated
        drains: the feed was rebased and the linked trees re-synchronised in
        full) | ``error``.
    """
    outcome = _ERROR
    try:
        plan = await _load_plan(user_id, provider)
        outcome = _NO_LINKED_FOLDER if plan is None else await _serve(user_id, plan)
        return outcome
    except _FeedUnavailable as unavailable:
        # Google did not serve the feed (measured: slow pages on a long feed) — expected,
        # not a defect: no exception trace for it in the error panel. Any other failure
        # of the wake, a provider's included, keeps its trace below.
        failure = unavailable.__cause__
        logger.warning(
            "rag_drive_push_feed_unavailable",
            user_id=str(user_id),
            cause=type(failure.__cause__).__name__ if failure and failure.__cause__ else None,
        )
        return outcome
    except Exception:
        logger.exception("rag_drive_push_reindex_failed", user_id=str(user_id))
        return outcome
    finally:
        rag_drive_push_reindex_total.labels(outcome=outcome).inc()


async def _load_plan(user_id: UUID, provider: str) -> _PushPlan | None:
    """Sources, channel token and credentials — one short session, closed on return."""
    async with DetachedConnectorService().unit_of_work() as service:
        linked = await RAGDriveSourceRepository(service.db).get_all_for_user(user_id)
        sources = [source for source in linked if source.provider == provider]
        if not sources:
            return None
        channel = await PushChannelRepository(service.db).get_for_user(
            user_id, provider, DRIVE_WATCH_TARGET
        )
        if channel is None or not channel.page_token:
            return None
        credentials = await service.get_connector_credentials(user_id, ConnectorType(provider))
        if credentials is None:
            return None
        return _PushPlan(
            provider=provider,
            channel_id=channel.id,
            token=str(channel.page_token),
            credentials=credentials,
            sources=tuple(SourceRoute.of(source) for source in sources),
        )


async def _serve(user_id: UUID, plan: _PushPlan) -> str:
    """Drain under bounds, offer the window, then move the token — or hold it."""
    client = drive_client_of(plan.provider, user_id, plan.credentials, DetachedConnectorService())
    try:
        router = ChangeRouter(plan.sources)
        # A push can trigger this at four in the morning; before it was recorded,
        # the person had no way to learn their drive had been opened.
        try:
            async with space_read(user_id=user_id, section=SECTION_DRIVE):
                last, end = await _drain(user_id, client, plan.token, router)
        except ChangesFeedLostError:
            logger.warning("rag_drive_push_feed_lost", user_id=str(user_id))
            return await _settle(user_id, plan, await _rebase(user_id, plan, client), _REBASED)
        rebasing = not last.drained and await _truncation_streak(user_id) >= (
            settings.rag_drive_push_max_consecutive_truncations
        )
        handover = await (
            _rebase(user_id, plan, client)
            if rebasing
            else _offer_window(user_id, plan.credentials, router, last)
        )
        return await _settle(user_id, plan, handover, _REBASED if rebasing else end)
    finally:
        await client.close()


async def _settle(user_id: UUID, plan: _PushPlan, handover: _Handover, end: str) -> str:
    """Move the token past what was handed over, or hold it for a tree still syncing."""
    if _LOCKED in handover.outcomes:
        return await _hold(user_id, plan.provider)
    await _advance(plan, handover.token)
    await _close_drain(user_id, plan.provider, end=end)
    return _REBASED if end == _REBASED else _aggregate(handover.outcomes)


async def _drain(
    user_id: UUID, client: Any, token: str, router: ChangeRouter
) -> tuple[ChangesPage, str]:
    """Route every page of one bounded drain; the last page says where it stopped.

    A page Google cannot serve after others were read ends the drain like a cut:
    measured on 2026-10-26, three wakes threw 9 to 12 s of pages away on one slow page,
    the token unmoved. With nothing read yet, the failure is the wake's.

    Returns:
        The last page read, and how the drain ended (``drained``, ``truncated`` or
        ``interrupted``).

    Raises:
        _FeedUnavailable: The FIRST page could not be read for want of the provider.
    """
    last: ChangesPage | None = None
    kept = 0
    try:
        async for page in iter_change_pages(client, token, DrainBounds.from_settings()):
            router.route(page.changes)
            last, kept = page, kept + 1
    except ExternalServiceError as exc:
        if last is None:
            raise _FeedUnavailable from exc
        logger.warning(
            "rag_drive_push_drain_interrupted",
            user_id=str(user_id),
            pages_kept=kept,
            cause=type(exc.__cause__).__name__ if exc.__cause__ else None,
        )
        return last, _INTERRUPTED
    if last is None:  # pragma: no cover - DrainBounds.max_pages >= 1 by settings
        raise RuntimeError("a drain read no page")
    return last, _DRAINED if last.drained else _TRUNCATED


async def _advance(plan: _PushPlan, token: str) -> None:
    """Move the channel's token past what was handed over — never over a newer one."""
    async with get_db_context() as db:
        moved = await PushChannelRepository(db).advance_page_token(
            plan.channel_id, expected=plan.token, new=token
        )
    if not moved:
        # The channel was re-opened (fresh baseline) or removed meanwhile.
        logger.info("rag_drive_push_token_superseded", channel_id=str(plan.channel_id))


def _aggregate(outcomes: Sequence[str]) -> str:
    """The wake's single outcome over the touched trees (work done first)."""
    return _REINDEXED if _REINDEXED in outcomes else _NO_LINKED_FOLDER


# ============================================================================
# Offering a window to its trees
# ============================================================================


async def _offer_window(
    user_id: UUID, credentials: ConnectorCredentials, router: ChangeRouter, last: ChangesPage
) -> _Handover:
    """Offer each touched tree its window; the feed resumes where the drain stopped."""
    outcomes = [await _offer(user_id, credentials, entry) for entry in router.touched()]
    return _Handover(outcomes=tuple(outcomes), token=last.resume_token)


async def _offer(user_id: UUID, credentials: ConnectorCredentials, entry: TouchedSource) -> str:
    """Hand one tree its window, under its sync lock, to a task of its own."""
    route = entry.source
    if len(entry.changes) > RAG_DRIVE_MAX_FILES_PER_SYNC:
        # More than one synchronisation indexes: the bounded walk reconciles
        # it, never a replay of every change.
        return await _resync_in_full(user_id, route)
    return await _launch_locked(
        route,
        user_id,
        lambda: _apply(user_id, credentials, entry),
        name=f"drive_push_apply_{route.id}",
    )


async def _resync_in_full(user_id: UUID, route: SourceRoute) -> str:
    """Hand the whole tree to a full synchronisation, as the manual path does."""
    return await _launch_locked(
        route,
        user_id,
        lambda: sync_folder_background(route.space_id, route.id, user_id),
        name=f"drive_sync_{route.id}",
    )


async def _launch_locked(
    route: SourceRoute, user_id: UUID, work: Callable[[], Coroutine[Any, Any, None]], *, name: str
) -> str:
    """Take the source's sync lock, then start ``work`` under it — never before.

    ``work`` is a factory: the coroutine exists only once the lock is held, so a
    refused lock leaves no coroutine that nobody awaits.
    """
    lease = background_source_lease("drive", route.id, route.space_id, user_id)
    async with get_db_context() as db:
        if not await RAGDriveSyncService(db).try_acquire_sync_lock(
            route.id, worker_id=lease.worker_id
        ):
            # Refused because the source is syncing — or because it is gone.
            gone = await RAGDriveSourceRepository(db).get_by_id(route.id) is None
            return _NO_LINKED_FOLDER if gone else _LOCKED
    safe_fire_and_forget(run_source_worker(lease, work), name=name)
    return _REINDEXED


async def _apply(user_id: UUID, credentials: ConnectorCredentials, entry: TouchedSource) -> None:
    """Apply one tree's window under its lease, then release it (COMPLETED or ERROR)."""
    route = entry.source
    client = drive_client_of(route.provider, user_id, credentials, DetachedConnectorService())
    try:
        async with get_db_context() as db:
            repo = RAGDriveSourceRepository(db)
            source = await repo.get_by_id(route.id)
            if source is None:
                return  # unlinked meanwhile: the lock went with the row
            try:
                work = await _apply_changes(db, client, entry, user_id)
                # The last change may only have READ (a removal of nothing):
                # end that transaction before the embeddings reach the network.
                await db.commit()
                values = await _indexed_window(db, source, work)
                if not work.failed:
                    values["folder_ids"] = list(entry.folder_ids)
                await repo.update(source, values)
            except SourceLeaseLost:
                raise
            except Exception as exc:  # noqa: BLE001 — the source must not stay locked
                await db.rollback()
                await db.refresh(source)
                await require_source_worker(db)
                await repo.update(source, _released_on_error(exc))
                logger.exception("rag_drive_push_reindex_source_failed", source_id=str(route.id))
            await db.commit()
    finally:
        await client.close()


async def _apply_changes(
    db: AsyncSession, client: Any, entry: TouchedSource, user_id: UUID
) -> _WindowWork:
    """Collect one window's ingestions without discarding declared failures."""
    jobs = RAGJobsRepository(db)
    work = _WindowWork()
    for change in entry.changes:
        work.add(await _apply_change(db, client, jobs, entry.source, change, user_id))
    return work


async def _apply_change(
    db: AsyncSession,
    client: Any,
    jobs: RAGJobsRepository,
    route: SourceRoute,
    change: dict[str, Any],
    user_id: UUID,
) -> IngestResult:
    """One change retains its explicit ingestion result, including a failure."""
    file = change.get("file") or {}
    file_id = str(change.get("fileId") or file.get("id") or "")
    if not file_id:
        return IngestResult("skipped")
    if change.get("removed") or file.get("trashed"):
        await remove_drive_document(
            db, space_id=route.space_id, source_id=route.id, user_id=user_id, file_id=file_id
        )
        return IngestResult("skipped")
    if not is_supported_drive_file(file):
        return IngestResult("skipped")
    await jobs.heartbeat_source(route.id, settings.rag_job_lease_ttl_seconds)
    return await ingest_drive_file(
        db, client, space_id=route.space_id, source_id=route.id, user_id=user_id, drive_file=file
    )


#: What an ingestion reads of a file, and whether it was trashed — asked of
#: the drive for each lost original (OneDrive answers its normalised item).
_RESTORE_FIELDS = ["id", "name", "mimeType", "modifiedTime", "size", "trashed"]


async def restore_files(source_id: UUID, user_id: UUID, file_ids: Sequence[str]) -> bool:
    """Download again, by id, the files whose originals were lost (ADR-395 §7).

    Each file is asked of the drive by the id its document stored and applied
    as a push window applies a change: ingested again while it is still there
    (its original gone, the freshness rule never calls it current), removed
    when it was deleted or trashed. Runs under the lease the caller took and
    releases the source as a window does, its routing set untouched.

    Args:
        source_id: The linked folder, already locked SYNCING by the caller.
        user_id: The owner.
        file_ids: The files whose originals were lost.

    Returns:
        True only when every requested file was reconciled and indexed;
        False on partial work, a missing source or an inactive connector.
    """
    async with get_db_context() as db:
        repo = RAGDriveSourceRepository(db)
        source = await repo.get_by_id(source_id)
        if source is None:
            return False
        route = SourceRoute.of(source)
        await db.commit()
        connectors = DetachedConnectorService()
        async with connectors.unit_of_work() as connector_service:
            credentials = await connector_service.get_connector_credentials(
                user_id, ConnectorType(route.provider)
            )
        if not credentials:
            await require_source_worker(db)
            await repo.update(
                source,
                _released_on_error(RuntimeError("The folder's drive connector is not active")),
            )
            await db.commit()
            return False
        client = drive_client_of(route.provider, user_id, credentials, connectors)
        try:
            async with space_read(user_id=user_id, section=SECTION_DRIVE):
                work = await _restore_window(db, client, route, file_ids, user_id)
                await db.commit()  # nothing held while the files embed (ADR-304)
                values = await _indexed_window(db, source, work)
            await repo.update(source, values)
            await db.commit()
        except SourceLeaseLost:
            raise
        except Exception as exc:
            await db.rollback()
            await db.refresh(source)
            await require_source_worker(db)
            await repo.update(source, _released_on_error(exc))
            await db.commit()
            raise
        finally:
            await client.close()
    return not work.failed


async def _restore_window(
    db: AsyncSession, client: Any, route: SourceRoute, file_ids: Sequence[str], user_id: UUID
) -> _WindowWork:
    """Each lost original's file as the drive has it now, applied as a change."""
    jobs = RAGJobsRepository(db)
    work = _WindowWork()
    for file_id in file_ids:
        # Renews the lease AND ends the transaction before the drive answers.
        await jobs.heartbeat_source(route.id, settings.rag_job_lease_ttl_seconds)
        try:
            change = await source_worker_external(partial(_current_change, client, file_id))
        except SourceLeaseLost:
            raise
        except Exception as exc:  # noqa: BLE001 — one file must not stop the pass
            logger.warning(
                "rag_drive_restore_file_unreadable",
                source_id=str(route.id),
                file_id=file_id,
                error_type=type(exc).__name__,
            )
            work.failed += 1
            continue
        work.add(await _apply_change(db, client, jobs, route, change, user_id))
    return work


async def _current_change(client: Any, file_id: str) -> dict[str, Any]:
    """What the drive says of one file now; a file it no longer has is a removal."""
    try:
        file = await client.get_file_metadata(file_id, fields=_RESTORE_FIELDS)
    except ConnectorAPIError as exc:
        if exc.upstream_status_code == 404:
            return {"fileId": file_id, "removed": True}
        raise
    return {"fileId": file_id, "file": file}


def _restored(ready: int) -> dict[str, Any]:
    """The release of a restoration pass: COMPLETED, its count read, nothing re-routed."""
    return {
        "sync_status": RAGDriveSyncStatus.COMPLETED,
        "last_sync_at": datetime.now(UTC),
        "synced_file_count": ready,
        "error_message": None,
        "lease_expires_at": None,
        "worker_id": None,
        "attempts": 0,
        "heartbeat_at": None,
    }


async def _indexed_window(
    db: AsyncSession, source: RAGDriveSource, work: _WindowWork
) -> dict[str, object]:
    """Only complete indexing closes a window; counts come from its actual ready rows."""
    _synced, failed = await process_queued(
        work.queued, source_id=source.id, source_table=DRIVE_SOURCE_TABLE
    )
    work.failed += failed
    await require_source_worker(db)
    ready = await RAGDocumentRepository(db).count_ready_drive_documents(source.id)
    if work.failed:
        return {
            **_released_on_error(RuntimeError("Synchronization incomplete; retry the source.")),
            "synced_file_count": ready,
        }
    return _restored(ready)


def _released_on_error(exc: Exception) -> dict[str, Any]:
    """An apply that failed: the source says so and is released, never left locked."""
    return {
        "sync_status": RAGDriveSyncStatus.ERROR,
        "error_message": str(exc)[:500],
        "lease_expires_at": None,
        "worker_id": None,
        "heartbeat_at": None,
    }


# ============================================================================
# Truncation streak, hold and rebase
# ============================================================================


def _streak_key(user_id: UUID) -> str:
    return f"{REDIS_KEY_DRIVE_PUSH_TRUNCATIONS_PREFIX}{user_id}"


async def _truncation_streak(user_id: UUID) -> int:
    """Count one more truncated drain; 0 when Redis cannot say (no breaker then).

    Best-effort by design: our own bookkeeping must never be the reason a wake
    fails — a lost streak only delays the rebase.
    """
    try:
        redis = await get_redis_cache()
        key = _streak_key(user_id)
        streak = int(await redis.incr(key))
        await redis.expire(key, RAG_DRIVE_PUSH_TRUNCATIONS_TTL_SECONDS)
        return streak
    except Exception as exc:  # noqa: BLE001 — see docstring
        logger.debug("rag_drive_push_streak_unavailable", error_type=type(exc).__name__)
        return 0


async def _close_drain(user_id: UUID, provider: str, *, end: str) -> None:
    """A drained or rebased feed ends the streak; a cut one continues next sweep."""
    rag_drive_push_drains_total.labels(end=end).inc()
    if end in _CUT_ENDS:
        await _requeue(user_id, provider)
        return
    await _reset_streak(user_id)


async def _hold(user_id: UUID, provider: str) -> str:
    """A tree refused its window: keep the token, replay the window next sweep."""
    rag_drive_push_drains_total.labels(end=_HELD).inc()
    await _requeue(user_id, provider)
    return _LOCKED


async def _requeue(user_id: UUID, provider: str) -> None:
    await enqueue_wake(
        await get_redis_cache(),
        user_id,
        provider,
        ttl_seconds=settings.push_wake_payload_ttl_seconds,
    )


async def _reset_streak(user_id: UUID) -> None:
    try:
        await (await get_redis_cache()).delete(_streak_key(user_id))
    except Exception as exc:  # noqa: BLE001 — a stale streak only rebases early
        logger.debug("rag_drive_push_streak_reset_failed", error_type=type(exc).__name__)


async def _rebase(user_id: UUID, plan: _PushPlan, client: Any) -> _Handover:
    """Stop replaying: the feed's CURRENT start, then every tree re-synchronised in full.

    The start token is read BEFORE the synchronisations begin: each walk then
    sees everything up to its own listing, and whatever changes after the
    token was read is still in the feed from it — nothing falls between.
    """
    start = str(await client.get_changes_start_page_token())
    outcomes = [await _resync_in_full(user_id, route) for route in plan.sources]
    logger.warning("rag_drive_push_feed_rebased", user_id=str(user_id), sources=len(plan.sources))
    return _Handover(outcomes=tuple(outcomes), token=start)
