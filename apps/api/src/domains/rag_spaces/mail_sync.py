"""Gmail label source for RAG spaces (ADR-262): ingestion and both ways in.

The opt-in is a Gmail label the user applies: every thread carrying it is
rendered as ONE Markdown document of the space and follows the label — a
new reply re-renders the thread, taking the label off removes the document.
Two ways in, one per-thread ingestion:

* the **full sync** (link, manual sync, reaper re-drive) lists the label's
  threads — ``sync_source`` — and anchors the Gmail history id it read
  BEFORE listing, so nothing that happens during the listing is missed;
* the **incremental path** (``apply_history``) reads Gmail's history from
  that anchor when a push notification wakes the user (ADR-261), revisits
  the threads the label was added to or removed from and the threads that
  received a message, and falls back to a full sync when the anchor expired.

The document steps are the ones every synced source shares
(``drive_ingest.create_pending_document`` / ``discard_document``); the
rendering is in ``mail_render.py``, the CRUD service in
``mail_source_service.py``.

Privacy: a thread is written to the space's storage tree and nowhere else —
no Redis cache, no log line carrying a subject or an address.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    RAG_MAIL_DOCUMENT_CONTENT_TYPE,
    RAG_MAIL_DOCUMENT_EXTENSION,
    RAG_MAIL_HISTORY_TYPES,
)
from src.core.exceptions import ConnectorAPIError
from src.domains.connectors.clients.gmail_history import read_history
from src.domains.rag_spaces.consultations import SECTION_MAIL, space_read
from src.domains.rag_spaces.drive_ingest import (
    DocumentProcessingArgs,
    IngestResult,
    discard_document,
    is_current,
    process_queued,
    store_synced,
    synced_standing,
)
from src.domains.rag_spaces.jobs_repository import MAIL_SOURCE_TABLE, RAGJobsRepository
from src.domains.rag_spaces.mail_render import document_name, render_thread, thread_carries
from src.domains.rag_spaces.mail_source_service import (
    RAGMailSyncService,
    gmail_client_or_none,
)
from src.domains.rag_spaces.models import (
    RAGDocumentSourceType,
    RAGMailSource,
    RAGSourceSyncStatus,
)
from src.domains.rag_spaces.native_job_abandonment import record_source_failure
from src.domains.rag_spaces.repository import RAGDocumentRepository, RAGMailSourceRepository
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    background_source_lease,
    current_source_worker,
    is_native_source_worker,
    native_source_limit,
    require_source_worker,
)
from src.domains.rag_spaces.source_worker_runtime import run_source_worker, source_worker_external
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_rag_spaces import (
    rag_mail_push_index_total,
    rag_mail_sync_runs_total,
    rag_mail_sync_threads_total,
)

logger = structlog.get_logger(__name__)

# Hard page bound for the incremental history sweep. Full label listings use
# their configured thread budget, including when a provider returns sparse pages.
_MAX_PAGES = 20


# ============================================================================
# Per-thread ingestion (shared by the full sync and the incremental path)
# ============================================================================


async def ingest_thread(
    db: AsyncSession,
    client: Any,
    *,
    space_id: UUID,
    source_id: UUID,
    user_id: UUID,
    thread_id: str,
    thread: dict[str, Any] | None = None,
) -> IngestResult:
    """Render one thread and create its PENDING document.

    An unchanged thread (same newest message) is skipped; a changed one
    stages a revision while its previous original and chunks remain usable.

    Args:
        db: Caller-owned session (committed after each durable step).
        client: A GoogleGmailClient bound to the user.
        space_id: Target space.
        source_id: The label source.
        user_id: Owner.
        thread_id: Gmail thread id.
        thread: The thread resource when the caller already fetched it.

    Returns:
        ``queued`` (with the processing kwargs), ``skipped`` or ``failed``;
        background ingestion failures are logged and returned explicitly.

    Raises:
        SourceLeaseLost: This worker no longer owns its source.
        Exception: A native application ingestion failed and must stop its job.
    """
    doc_repo = RAGDocumentRepository(db)
    try:
        if thread is None:
            fetched: dict[str, Any] = await source_worker_external(
                lambda: client.get_thread(thread_id)
            )
            thread = fetched
        # Off the event loop: each message's layout is parsed (ADR-287 amendment 2026-11-15).
        rendered = await asyncio.to_thread(
            render_thread, thread, max_chars=settings.rag_mail_max_thread_chars
        )
        existing = await doc_repo.get_by_mail_thread_id(space_id, thread_id)
        standing = await synced_standing(
            existing,
            lambda doc: is_current(
                doc,
                stored_stamp=doc.mail_last_message_at,
                source_stamp=rendered.last_message_at,
            ),
        )
        if standing == "whole":
            rag_mail_sync_threads_total.labels(result="skipped").inc()
            return IngestResult("skipped")
        if (
            standing == "absent"
            and await doc_repo.count_for_space(space_id) >= settings.rag_spaces_max_docs_per_space
        ):
            logger.warning("rag_mail_sync_doc_limit", space_id=str(space_id))
            return IngestResult("skipped")
        return await store_synced(
            db,
            existing,
            lost_only=standing == "lost",
            content=rendered.markdown.encode("utf-8"),
            extension=RAG_MAIL_DOCUMENT_EXTENSION,
            original_name=document_name(rendered, thread_id),
            content_type=RAG_MAIL_DOCUMENT_CONTENT_TYPE,
            source_fields={
                "source_type": RAGDocumentSourceType.MAIL,
                "mail_source_id": source_id,
                "mail_thread_id": thread_id,
                "mail_last_message_at": rendered.last_message_at,
            },
            user_id=user_id,
            space_id=space_id,
            counter=rag_mail_sync_threads_total,
        )
    except SourceLeaseLost:
        raise
    except Exception:
        if is_native_source_worker():
            raise
        rag_mail_sync_threads_total.labels(result="failed").inc()
        logger.exception("rag_mail_sync_thread_error", thread_id=thread_id)
        return IngestResult("failed")


async def remove_thread_document(
    db: AsyncSession,
    *,
    space_id: UUID,
    source_id: UUID,
    user_id: UUID,
    thread_id: str,
) -> bool:
    """Delete the document a thread produced for this source, if any."""
    try:
        doc = await RAGDocumentRepository(db).get_by_mail_thread_id(space_id, thread_id)
        if doc is None or doc.mail_source_id != source_id:
            return False
        await discard_document(db, doc, user_id=user_id, space_id=space_id)
        rag_mail_sync_threads_total.labels(result="deleted").inc()
        return True
    except SourceLeaseLost:
        raise
    except Exception:
        logger.exception("rag_mail_sync_delete_error", thread_id=thread_id)
        raise


# ============================================================================
# Source lifecycle helpers
# ============================================================================


def _history_id(value: object) -> int | None:
    try:
        return int(str(value)) if value not in (None, "") else None
    except ValueError:
        return None


async def _complete_source(
    db: AsyncSession, source: RAGMailSource, *, ready_count: int | None = None, **fields: Any
) -> None:
    """COMPLETED with the lease released; ``fields`` carry the run's counts."""
    await require_source_worker(db)
    ready = (
        ready_count
        if ready_count is not None
        else await RAGDocumentRepository(db).count_ready_mail_documents(source.id)
    )
    await RAGMailSourceRepository(db).update(
        source,
        {
            "sync_status": RAGSourceSyncStatus.COMPLETED,
            "last_sync_at": datetime.now(UTC),
            "synced_thread_count": ready,
            "error_message": None,
            "lease_expires_at": None,
            "worker_id": None,
            "attempts": 0,
            "heartbeat_at": None,
            **fields,
        },
    )
    await db.commit()


async def _fail_source(db: AsyncSession, source: RAGMailSource, message: str) -> None:
    """ERROR with the lease released — a failed source never stays locked."""
    await require_source_worker(db)
    # Rollback expires ORM fields. Refresh explicitly before repository.update
    # reads them; an implicit refresh would fail outside SQLAlchemy's await.
    await db.refresh(source)
    await RAGMailSourceRepository(db).update(
        source,
        {
            "sync_status": RAGSourceSyncStatus.ERROR,
            "error_message": message[:500],
            "lease_expires_at": None,
            "worker_id": None,
            "heartbeat_at": None,
        },
    )
    await db.commit()


# ============================================================================
# Full sync
# ============================================================================


@dataclass(frozen=True, slots=True)
class MailThreadListing:
    ids: tuple[str, ...]
    complete: bool


async def _list_label_threads(client: Any, label_id: str, max_threads: int) -> MailThreadListing:
    """Unique thread ids with an explicit census-completeness verdict.

    Allow one page per admitted thread: even single-item pages can fill the
    configured budget, while an upstream returning no new ids stays bounded.
    """
    ids: list[str] = []
    seen: set[str] = set()
    token: str | None = None
    overflow = False
    for _ in range(max_threads):
        if len(ids) >= max_threads:
            break
        page = await source_worker_external(
            partial(
                client.list_threads,
                label_ids=[label_id],
                max_results=min(100, max_threads - len(ids)),
                page_token=token,
            )
        )
        for item in page.get("threads", []):
            identity = item.get("id")
            if not isinstance(identity, str) or not identity:
                raise ValueError("Provider returned an invalid thread identity")
            if identity in seen:
                continue
            if len(ids) >= max_threads:
                overflow = True
                break
            ids.append(identity)
            seen.add(identity)
        token = page.get("nextPageToken")
        if not token:
            break
    return MailThreadListing(tuple(ids), not token and not overflow)


async def sync_source(
    db: AsyncSession, client: Any, source: RAGMailSource, *, user_id: UUID
) -> bool:
    """The full sync body: the caller holds the SYNCING lock and owns db/client.

    Anchors the history id BEFORE listing (a message arriving during the
    listing is then replayed by the next incremental pass, where the
    unchanged check makes the replay free), ingests every thread under the
    label, removes the documents whose thread no longer carries it, embeds,
    and completes the source with exact counts.
    """
    doc_repo = RAGDocumentRepository(db)
    jobs = RAGJobsRepository(db)
    # The caller's reads end before Gmail is asked (ADR-304); every thread
    # read below follows a lease heartbeat, which commits.
    await db.commit()
    profile = await source_worker_external(client.get_profile)
    anchor = _history_id(profile.get("historyId"))
    max_threads = native_source_limit(settings.rag_mail_max_threads_per_sync, "max_items")
    listing = await _list_label_threads(client, source.label_id, max_threads)
    thread_ids = listing.ids
    if not listing.complete:
        logger.warning(
            "rag_mail_sync_pagination_cap", source_id=str(source.id), thread_count=len(thread_ids)
        )
    queued: list[DocumentProcessingArgs] = []
    failed = skipped = 0
    for thread_id in thread_ids:
        # Renew the lease before each (slow) thread read so a live sync is
        # never reclaimed by the reaper mid-flight.
        await jobs.heartbeat_source(
            source.id, settings.rag_job_lease_ttl_seconds, table=MAIL_SOURCE_TABLE
        )
        result = await ingest_thread(
            db,
            client,
            space_id=source.space_id,
            source_id=source.id,
            user_id=user_id,
            thread_id=thread_id,
        )
        if result.outcome == "queued" and result.process_kwargs:
            queued.append(result.process_kwargs)
        elif result.outcome == "failed":
            failed += 1
        else:
            skipped += 1
    existing = await doc_repo.get_mail_thread_ids_for_source(source.id)
    removed = existing - set(thread_ids) if listing.complete else set()
    for thread_id in removed:
        await remove_thread_document(
            db,
            space_id=source.space_id,
            source_id=source.id,
            user_id=user_id,
            thread_id=thread_id,
        )
    # The loop's reads and writes end before the threads embed (ADR-304):
    # each document embeds on a session of its own, for seconds to minutes.
    await db.commit()
    synced, embed_failed = await process_queued(
        queued,
        source_id=source.id,
        source_table=MAIL_SOURCE_TABLE,
        counter=rag_mail_sync_threads_total,
    )
    completed = await _finish_full_sync(
        db, source, len(thread_ids), listing.complete, anchor, failed=failed + embed_failed
    )
    logger.info(
        "rag_mail_sync_complete" if completed else "rag_mail_sync_partial",
        source_id=str(source.id),
        threads=len(thread_ids),
        synced=synced,
        failed_fetch=failed,
        failed_embedding=embed_failed,
        skipped=skipped,
        removed=len(removed),
    )
    return completed


async def _finish_full_sync(
    db: AsyncSession,
    source: RAGMailSource,
    thread_count: int,
    complete_listing: bool,
    anchor: int | None,
    *,
    failed: int = 0,
) -> bool:
    ready_count: int | None = None
    if current_source_worker() is not None:
        await require_source_worker(db)
        ready_count = await RAGDocumentRepository(db).count_ready_mail_documents(source.id)
    completed = (
        complete_listing and failed == 0 and (ready_count is None or ready_count == thread_count)
    )
    if completed:
        await _complete_source(
            db,
            source,
            thread_count=thread_count,
            last_history_id=anchor or source.last_history_id,
            ready_count=ready_count,
        )
    else:
        if ready_count is not None:
            await RAGMailSourceRepository(db).update(source, {"synced_thread_count": ready_count})
        await _fail_source(
            db,
            source,
            (
                "Source listing incomplete; unseen documents and the previous history anchor were retained."
                if not complete_listing
                else "Synchronization incomplete; consult document states and confirm a new synchronization to retry."
            ),
        )
    return completed


async def sync_label_background(source_id: UUID, user_id: UUID) -> None:
    """Background coroutine for a full label sync (own session, own client).

    Args:
        source_id: The label source, already locked SYNCING by the caller.
        user_id: Owning user.
    """
    rag_mail_sync_runs_total.labels(status="started").inc()
    try:
        async with get_db_context() as db:
            if current_source_worker() is not None:
                await require_source_worker(db, source_id=source_id, kind="mail", actor_id=user_id)
                await db.commit()
            source = await RAGMailSourceRepository(db).get_by_id(source_id)
            if source is None:
                logger.warning("rag_mail_sync_source_not_found", source_id=str(source_id))
                return
            await db.commit()
            client = await gmail_client_or_none(db, user_id)
            if client is None:
                await _fail_source(db, source, "Gmail connector not active")
                rag_mail_sync_runs_total.labels(status="error").inc()
                return
            try:
                # ONE consultation for the act: the person asked for this label
                # to be kept indexed, and honouring it opens their mailbox.
                async with space_read(user_id=user_id, section=SECTION_MAIL):
                    completed = await sync_source(db, client, source, user_id=user_id)
            finally:
                await client.close()
        rag_mail_sync_runs_total.labels(status="completed" if completed else "error").inc()
    except SourceLeaseLost:
        rag_mail_sync_runs_total.labels(status="error").inc()
        logger.warning("rag_mail_sync_lease_lost", source_id=str(source_id))
    except Exception as exc:
        logger.exception("rag_mail_sync_fatal", source_id=str(source_id))
        rag_mail_sync_runs_total.labels(status="error").inc()
        try:
            async with get_db_context() as db:
                source = await RAGMailSourceRepository(db).get_by_id(source_id)
                if source is not None:
                    await record_source_failure(db, source, exc)
        except Exception:
            logger.exception("rag_mail_sync_error_update_failed", source_id=str(source_id))


# ============================================================================
# Incremental path (push-driven, ADR-261)
# ============================================================================


async def _history_pages(
    client: Any, source: RAGMailSource
) -> tuple[list[dict[str, Any]], int | None]:
    """Every history record since the source's anchor, and the new anchor.

    Bounded by ``_MAX_PAGES``: this runs inside the leader-elected sweep, and
    an upstream that keeps handing out a next-page token must cost one sweep,
    not the process. A truncated read is not a loss — the anchor only advances
    to what was actually read, so the next pass resumes there.
    """
    # The one history reader (gmail_history): a whole read resumes from the
    # mailbox's id, a cut one AFTER its last record — never past what it did not
    # see. Keeping the old anchor on a cut re-read the same pages every pass, and
    # a backlog larger than the bound never drained (ADR-185 amendment 2026-11-15).
    read = await source_worker_external(
        partial(
            read_history,
            client,
            str(source.last_history_id),
            pages_max=_MAX_PAGES,
            history_types=RAG_MAIL_HISTORY_TYPES,
            label_id=source.label_id,
        )
    )
    if not read.complete:
        logger.warning("rag_mail_history_pages_capped", source_id=str(source.id))
    return read.records, _history_id(read.resume_from)


def threads_to_revisit(records: list[dict[str, Any]], label_id: str, indexed: set[str]) -> set[str]:
    """The threads a history page makes worth re-reading.

    A label added or removed on any message, or a message added to a thread
    that is indexed or already carries the label. Reading the thread decides
    what to do: it carries the label → (re)render; it does not → remove.
    """
    ids: set[str] = set()
    for record in records:
        for change in list(record.get("labelsAdded", [])) + list(record.get("labelsRemoved", [])):
            if label_id in (change.get("labelIds") or []):
                thread_id = (change.get("message") or {}).get("threadId")
                if thread_id:
                    ids.add(str(thread_id))
        for added in record.get("messagesAdded", []):
            message = added.get("message") or {}
            thread_id = str(message.get("threadId") or "")
            if thread_id and (thread_id in indexed or label_id in (message.get("labelIds") or [])):
                ids.add(thread_id)
    return ids


async def revisit_threads(
    db: AsyncSession,
    client: Any,
    source: RAGMailSource,
    *,
    user_id: UUID,
    thread_ids: Iterable[str],
) -> tuple[list[DocumentProcessingArgs], int, int]:
    """Bring each named thread's document in line with Gmail, by its id.

    Shared by the incremental pass and the restoration of lost originals
    (ADR-395 §7): a thread that still carries the label is ingested — rendered
    again when it changed or when its original is gone —, one that left the
    label is removed. The lease is renewed (and its transaction ended) before
    each read of Gmail; a thread that cannot be read never stops the pass.

    Args:
        db: The caller's session; the caller commits after the pass.
        client: A Gmail client bound to the owner.
        source: The label source, its lease held by the caller.
        user_id: The owner.
        thread_ids: The Gmail threads to revisit.

    Returns:
        Processing kwargs, changed threads and failed reads/ingestions. A
        failed thread keeps the caller's history anchor at its previous value.
    """
    jobs = RAGJobsRepository(db)
    queued: list[DocumentProcessingArgs] = []
    changed = failed = 0
    for thread_id in thread_ids:
        await jobs.heartbeat_source(
            source.id, settings.rag_job_lease_ttl_seconds, table=MAIL_SOURCE_TABLE
        )
        try:
            thread = await source_worker_external(partial(client.get_thread, thread_id))
        except SourceLeaseLost:
            raise
        except Exception as exc:  # noqa: BLE001 — one thread must not stop the pass
            rag_mail_sync_threads_total.labels(result="failed").inc()
            logger.warning(
                "rag_mail_history_thread_failed",
                thread_id=thread_id,
                error_type=type(exc).__name__,
            )
            failed += 1
            continue
        if thread_carries(thread, source.label_id):
            result = await ingest_thread(
                db,
                client,
                space_id=source.space_id,
                source_id=source.id,
                user_id=user_id,
                thread_id=thread_id,
                thread=thread,
            )
            if result.outcome == "queued" and result.process_kwargs:
                queued.append(result.process_kwargs)
                changed += 1
            elif result.outcome == "failed":
                failed += 1
        elif await remove_thread_document(
            db,
            space_id=source.space_id,
            source_id=source.id,
            user_id=user_id,
            thread_id=thread_id,
        ):
            changed += 1
    return queued, changed, failed


async def _index_revisited(
    db: AsyncSession, source: RAGMailSource, queued: list[DocumentProcessingArgs], failed: int
) -> bool:
    """Keep successful documents, but never advance past a missing one."""
    await db.commit()
    _synced, embed_failed = await process_queued(
        queued,
        source_id=source.id,
        source_table=MAIL_SOURCE_TABLE,
        counter=rag_mail_sync_threads_total,
    )
    if failed or embed_failed:
        await _fail_source(
            db, source, "Synchronization incomplete; the previous history anchor was retained."
        )
        return False
    return True


async def restore_threads(source_id: UUID, user_id: UUID, thread_ids: Sequence[str]) -> bool:
    """Render again, by id, the threads whose originals were lost (ADR-395 §7).

    A full sync is no way back: it lists the label's newest
    ``rag_mail_max_threads_per_sync`` threads, from the first page every time,
    and an older lost thread is never among them. This pass reads each one by
    the id its document stored, under the lease the caller took, and releases
    the source as the incremental pass does — its history anchor untouched.

    Args:
        source_id: The label source, already locked SYNCING by the caller.
        user_id: The owner.
        thread_ids: The threads whose originals were lost.

    Returns:
        True only when every requested thread was reconciled and indexed;
        False on partial work, a missing source or an inactive connector.
    """
    async with get_db_context() as db:
        source = await RAGMailSourceRepository(db).get_by_id(source_id)
        if source is None:
            return False
        await db.commit()
        client = await gmail_client_or_none(db, user_id)
        if client is None:
            await _fail_source(db, source, "Gmail connector not active")
            return False
        try:
            async with space_read(user_id=user_id, section=SECTION_MAIL):
                queued, _changed, failed = await revisit_threads(
                    db, client, source, user_id=user_id, thread_ids=thread_ids
                )
                if not await _index_revisited(db, source, queued, failed):
                    return False
            await _complete_source(db, source)
        except SourceLeaseLost:
            raise
        except Exception as exc:
            await db.rollback()
            await record_source_failure(db, source, exc)
            raise
        finally:
            await client.close()
    return True


async def apply_history(
    db: AsyncSession, client: Any, source: RAGMailSource, *, user_id: UUID
) -> str:
    """Apply what changed since the source's anchor; advance the anchor.

    Returns:
        ``indexed`` (at least one document changed), ``nothing``, ``no_anchor``
        (never fully synced — the caller runs a full sync) or ``expired``
        (Gmail no longer serves the anchor — same fallback), or ``error``
        (partial work; the previous anchor is retained).
    """
    if source.last_history_id is None:
        return "no_anchor"
    try:
        records, new_id = await _history_pages(client, source)
    except ConnectorAPIError as exc:
        if exc.upstream_status_code != 404:
            raise
        logger.info(
            "rag_mail_history_expired", source_id=str(source.id), upstream_status=exc.status_code
        )
        return "expired"
    indexed = await RAGDocumentRepository(db).get_mail_thread_ids_for_source(source.id)
    queued, changed, failed = await revisit_threads(
        db,
        client,
        source,
        user_id=user_id,
        thread_ids=sorted(threads_to_revisit(records, source.label_id, indexed)),
    )
    if not await _index_revisited(db, source, queued, failed):
        return "error"
    await _complete_source(db, source, last_history_id=new_id or source.last_history_id)
    return "indexed" if changed else "nothing"


def _aggregate(outcomes: list[str]) -> str:
    for outcome in ("indexed", "resynced", "error", "locked", "nothing"):
        if outcome in outcomes:
            return outcome
    return "no_source"


async def _serve_source(
    db: AsyncSession, client: Any, service: RAGMailSyncService, source: RAGMailSource, user_id: UUID
) -> str:
    lease = background_source_lease("mail", source.id, source.space_id, user_id)
    if not await service.try_acquire_sync_lock(source.id, worker_id=lease.worker_id):
        return "locked"
    return await run_source_worker(
        lease, partial(_serve_claimed_source, db, client, source, user_id)
    )


async def _serve_claimed_source(
    db: AsyncSession, client: Any, source: RAGMailSource, user_id: UUID
) -> str:
    """Replay a push under the exact claim acquired by its caller."""
    source_id = source.id
    try:
        # The lease was written by SQL the session never saw, on a row loaded
        # before it. Read the row we now own: the release only writes what
        # differs from the loaded state, and against the stale one it would
        # leave the source SYNCING for the reaper to "recover" with a full sync
        # after every push. It is also the anchor to resume from, should
        # another worker have advanced it. Inside the try: the lease is held.
        await db.refresh(source)
        await db.commit()
        result = await apply_history(db, client, source, user_id=user_id)
        if result in {"no_anchor", "expired"}:
            completed = await sync_source(db, client, source, user_id=user_id)
            return "resynced" if completed else "error"
        return result
    except SourceLeaseLost:
        logger.warning("rag_mail_push_source_lease_lost", source_id=str(source_id))
        return "error"
    except Exception as exc:  # noqa: BLE001 — settle only this still-live owner
        await db.rollback()
        await _fail_source(db, source, str(exc))
        logger.exception("rag_mail_push_index_source_failed", source_id=str(source_id))
        return "error"


async def index_mail_sources_from_push(user_id: UUID) -> str:
    """Serve a Gmail push notification as incremental indexing of the user's label sources.

    Args:
        user_id: The push channel's owner.

    Returns:
        A bounded outcome: ``indexed`` | ``nothing`` | ``no_source`` |
        ``locked`` | ``resynced`` | ``error``.
    """
    outcome = "error"
    try:
        async with get_db_context() as db:
            sources = await RAGMailSourceRepository(db).get_all_for_user(user_id)
            client = await gmail_client_or_none(db, user_id) if sources else None
            if client is None:
                outcome = "no_source"
                return outcome
            service = RAGMailSyncService(db)
            outcomes: list[str] = []
            try:
                # ONE consultation for the push, as the Drive push files its own:
                # a push can open the mailbox at four in the morning, and an
                # unrecorded read leaves the person no way to learn it was opened.
                async with space_read(user_id=user_id, section=SECTION_MAIL):
                    for source in sources:
                        # A previous source's rollback expires every loaded row.
                        await db.refresh(source)
                        outcomes.append(await _serve_source(db, client, service, source, user_id))
            finally:
                await client.close()
            outcome = _aggregate(outcomes)
            return outcome
    except Exception:
        logger.exception("rag_mail_push_index_failed", user_id=str(user_id))
        outcome = "error"
        return outcome
    finally:
        rag_mail_push_index_total.labels(outcome=outcome).inc()
