"""Atomic durable-job operations for RAG documents (audit F001, Phase 1).

Turns ``RAGDocument`` into a leased job. A worker CLAIMs a ``PENDING`` document
(atomic ``PENDING → PROCESSING``), renews a lease HEARTBEAT while working, then
COMPLETEs (``→ READY``, attempts reset) or FAILs (``→ ERROR`` once attempts reach
the bound, else ``→ PENDING`` for a bounded retry). ``fetch_recoverable_documents``
surfaces the jobs the reaper must requeue: ``PROCESSING`` with an expired/absent
lease, plus orphaned ``PENDING`` (created but never claimed — a crash right after
upload).

Every mutation is a single atomic ``UPDATE ... WHERE`` (imitates
``scheduled_actions/repository.py`` and ``drive_sync.try_acquire_sync_lock``), so
concurrent workers cannot double-claim: only one transaction can flip a given row
out of ``PENDING``.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import RAG_JOB_WORKER_ID_MAX_LENGTH
from src.domains.rag_spaces.models import (
    RAGDocumentErrorCode,
    RAGDocumentStatus,
    RAGDriveSyncStatus,
)
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    current_source_worker,
    require_source_worker,
)

DRIVE_SOURCE_TABLE = "rag_drive_sources"
MAIL_SOURCE_TABLE = "rag_mail_sources"
_SOURCE_TABLES: frozenset[str] = frozenset({DRIVE_SOURCE_TABLE, MAIL_SOURCE_TABLE})

# The scan and the mutation must judge exactly the same live state. A scan's row
# locks end before a reaper worker starts, so only the UPDATE can grant recovery.
_RECOVERABLE_DOCUMENT = """
    (status IN (:proc, :reindexing)
     AND (lease_expires_at IS NULL OR lease_expires_at <= clock_timestamp()))
    OR (status = :pending
        AND (worker_id IS NULL OR lease_expires_at <= clock_timestamp())
        AND COALESCE(heartbeat_at, created_at)
            < clock_timestamp() - (:grace * interval '1 second')
        AND NOT EXISTS (
            SELECT 1 FROM rag_drive_sources s
            WHERE s.id = rag_documents.drive_source_id AND s.sync_status = :syncing
            AND s.lease_expires_at > clock_timestamp()
        )
        AND NOT EXISTS (
            SELECT 1 FROM rag_mail_sources m
            WHERE m.id = rag_documents.mail_source_id AND m.sync_status = :syncing
            AND m.lease_expires_at > clock_timestamp()
        ))
"""


def _recovery_parameters(grace_s: int) -> dict[str, object]:
    """One status vocabulary and grace window for discovery and admission."""
    return {
        "proc": RAGDocumentStatus.PROCESSING,
        "reindexing": RAGDocumentStatus.REINDEXING,
        "pending": RAGDocumentStatus.PENDING,
        "syncing": RAGDriveSyncStatus.SYNCING,
        "grace": grace_s,
    }


def source_table(table: str) -> str:
    """The synced-source table name, or ``ValueError`` — never an arbitrary string."""
    if table not in _SOURCE_TABLES:
        msg = f"not a synced-source table: {table!r}"
        raise ValueError(msg)
    return table


def validate_source_worker_id(worker_id: str) -> None:
    if (
        not isinstance(worker_id, str)
        or not 1 <= len(worker_id) <= RAG_JOB_WORKER_ID_MAX_LENGTH
        or not worker_id.isascii()
        or not all(character.isalnum() or character in "_-" for character in worker_id)
    ):
        raise ValueError("Invalid source worker identity")


class RAGJobsRepository:
    """Atomic claim/heartbeat/complete/fail + recovery scan for document jobs."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def claim_document(self, document_id: UUID, worker_id: str, lease_ttl_s: int) -> bool:
        """Atomically claim a PENDING document (→ PROCESSING). True iff claimed."""
        res = await self.db.execute(
            text(
                "UPDATE rag_documents SET status = :proc, "
                "lease_expires_at = now() + (:ttl * interval '1 second'), "
                "heartbeat_at = now(), attempts = attempts + 1, worker_id = :wid "
                "WHERE id = :id AND status = :pending AND worker_id IS NULL"
            ),
            {
                "proc": RAGDocumentStatus.PROCESSING,
                "ttl": lease_ttl_s,
                "wid": worker_id,
                "id": str(document_id),
                "pending": RAGDocumentStatus.PENDING,
            },
        )
        await self.db.commit()
        return (getattr(res, "rowcount", 0) or 0) > 0

    async def heartbeat_document(self, document_id: UUID, worker_id: str, lease_ttl_s: int) -> bool:
        """Renew only this live owner; an expired owner cannot revive its claim."""
        res = await self.db.execute(
            text(
                "UPDATE rag_documents SET "
                "lease_expires_at = clock_timestamp() + (:ttl * interval '1 second'), "
                "heartbeat_at = clock_timestamp() "
                "WHERE id = :id AND worker_id = :wid AND status = :proc "
                "AND lease_expires_at > clock_timestamp()"
            ),
            {
                "ttl": lease_ttl_s,
                "id": str(document_id),
                "wid": worker_id,
                "proc": RAGDocumentStatus.PROCESSING,
            },
        )
        await self.db.commit()
        return (getattr(res, "rowcount", 0) or 0) > 0

    async def defer_document(self, document_id: UUID, worker_id: str) -> bool:
        """Release this live owner without consuming a retry for a quota refusal.

        The existing pending grace window bounds recovery. Serving chunks and
        the durable rebuild target remain intact; a successor cannot be released.
        """
        result = await self.db.execute(
            text(
                "UPDATE rag_documents SET status = :pending, "
                "attempts = GREATEST(attempts - 1, 0), worker_id = NULL, "
                "lease_expires_at = NULL, heartbeat_at = clock_timestamp(), "
                "error_message = NULL, error_code = NULL "
                "WHERE id = :id AND worker_id = :wid AND status = :proc "
                "AND lease_expires_at > clock_timestamp()"
            ),
            {
                "id": document_id,
                "wid": worker_id,
                "pending": RAGDocumentStatus.PENDING,
                "proc": RAGDocumentStatus.PROCESSING,
            },
        )
        await self.db.commit()
        return (getattr(result, "rowcount", 0) or 0) > 0

    async def fail_or_retry_document(
        self, document_id: UUID, error: str, max_attempts: int, *, worker_id: str
    ) -> str | None:
        """ERROR once attempts reach ``max_attempts``, else back to PENDING.

        Returns the resulting status, or None if this live owner no longer holds
        the document. ``attempts`` was already incremented by the
        claim, so a document that has been claimed ``max_attempts`` times is
        dead-lettered to ERROR — named ``retries_exhausted`` for the person, the
        technical message kept beside it; otherwise it returns to PENDING for
        another try, with no code, since it is not in error.
        """
        status = await self._settle_document_failure(
            document_id,
            error,
            max_attempts,
            "worker_id = :wid AND status = :proc AND lease_expires_at > clock_timestamp()",
            {"wid": worker_id, "proc": RAGDocumentStatus.PROCESSING},
        )
        await self.db.commit()
        return status

    async def recover_document(
        self, document_id: UUID, max_attempts: int, grace_s: int
    ) -> str | None:
        """Requeue a still-recoverable job, retaining its lock in the caller's transaction.

        A caller snapshots the locked document's current arguments before commit.
        A fresh owner, terminal result or live source refuses recovery with None.
        """
        return await self._settle_document_failure(
            document_id,
            "recovered from stuck lease (worker crash)",
            max_attempts,
            _RECOVERABLE_DOCUMENT,
            _recovery_parameters(grace_s),
        )

    async def abandon_document(
        self, document_id: UUID, max_attempts: int, *, worker_id: str
    ) -> str | None:
        """A joined worker closes its own unfinished attempt, even if its lease just expired.

        Unlike crash recovery this caller knows its work has stopped. The exact
        token still fences a successor; a published or failed row is untouched.
        """
        return await self._settle_document_failure(
            document_id,
            "Processing owner stopped before publication",
            max_attempts,
            "worker_id = :wid AND status = :proc",
            {"wid": worker_id, "proc": RAGDocumentStatus.PROCESSING},
        )

    async def _settle_document_failure(
        self,
        document_id: UUID,
        error: str,
        max_attempts: int,
        predicate: str,
        parameters: dict[str, object],
    ) -> str | None:
        """Apply a bounded retry only under the caller's internal SQL predicate."""
        res = await self.db.execute(
            text(
                "UPDATE rag_documents SET "
                "status = CASE WHEN attempts >= :max THEN :error ELSE :pending END, "
                "error_code = CASE WHEN attempts >= :max THEN :code ELSE NULL END, "
                "error_message = :msg, lease_expires_at = NULL, worker_id = NULL, "
                "heartbeat_at = clock_timestamp() "
                f"WHERE id = :id AND ({predicate}) "
                "RETURNING status"
            ),
            {
                "max": max_attempts,
                "error": RAGDocumentStatus.ERROR,
                "pending": RAGDocumentStatus.PENDING,
                "code": RAGDocumentErrorCode.RETRIES_EXHAUSTED.value,
                "msg": error,
                "id": str(document_id),
                **parameters,
            },
        )
        row = res.first()
        return str(row[0]) if row else None

    async def fetch_recoverable_documents(self, grace_s: int, limit: int) -> list[UUID]:
        """IDs the reaper must requeue: stuck PROCESSING/REINDEXING + stale PENDING.

        Three recoverable shapes:

        * ``PROCESSING`` with an expired/absent lease — the worker died.
        * ``PENDING`` untouched for longer than the grace window
          (``COALESCE(heartbeat_at, created_at)``: a fresh upload has no
          heartbeat, while a claimed-then-requeued or reindex-requeued document
          carries the last owner's timestamp — keying on ``created_at`` alone
          left requeued documents unrecoverable, and keying on
          ``heartbeat_at IS NULL`` alone made old requeued rows invisible).
        * Legacy ``REINDEXING`` with no live lease — the pre-durable reindex
          flow stranded documents in that transient status on crash; the
          rewritten flow never writes it, so any such row is recoverable debt.

        A live document revision retains its status and is never recoverable.
        A PENDING document whose Drive source is actively SYNCING under a live
        lease is a *live* job — its sync created it and will claim it once the
        remaining downloads finish (which can take longer than the grace window
        on large folders). Requeuing it here would race the live sync (audit
        F001 residual: double owner). It is excluded until the source lease
        expires; a crash kills the source heartbeat, so both the source and its
        stranded PENDING documents become recoverable within one lease TTL.
        Upload documents (``drive_source_id IS NULL``) are unaffected.

        Uses ``FOR UPDATE SKIP LOCKED`` to avoid contention during discovery.
        ``recover_document`` must recheck this predicate when acting on an ID.
        """
        res = await self.db.execute(
            text(
                f"SELECT id FROM rag_documents WHERE {_RECOVERABLE_DOCUMENT} "
                "ORDER BY created_at, id LIMIT :limit FOR UPDATE SKIP LOCKED"
            ),
            {
                **_recovery_parameters(grace_s),
                "limit": limit,
            },
        )
        return [row[0] for row in res.fetchall()]

    async def requeue_documents_for_reindex(
        self, document_ids: list[UUID], *, include_errors: bool = True
    ) -> int:
        """Durably mark documents as reindex work: ``READY``/``ERROR`` → ``PENDING``.

        This UPDATE **is** the persistent reindex job state (audit F001): once
        committed, every marked document is drained either by the in-process
        reindex loop or — after any crash/restart — by the regular document
        reaper, both through the same atomic claim. Stamps ``heartbeat_at`` so
        a healthy reindex has one grace window to reach each document before
        the reaper may take over (claim exclusivity keeps that takeover safe).
        Only READY/ERROR rows without a live revision owner are flipped; a
        PENDING/PROCESSING document already has durable work. Returns the requeued count.

        Runs in the CALLER's transaction and never commits (audit F001, V8):
        the requeue must land in the same commit as the destructive
        dimension-change DDL — see ``reindex._persist_reindex_intent``.
        """
        if not document_ids:
            return 0
        res = await self.db.execute(
            text(
                "UPDATE rag_documents SET status = :pending, heartbeat_at = now(), "
                "lease_expires_at = NULL, worker_id = NULL, attempts = 0, "
                "error_message = NULL, error_code = NULL "
                "WHERE id = ANY(:ids) AND status IN (:ready, :error) "
                "AND (worker_id IS NULL OR lease_expires_at <= clock_timestamp())"
            ),
            {
                "pending": RAGDocumentStatus.PENDING,
                "ready": RAGDocumentStatus.READY,
                "error": RAGDocumentStatus.ERROR if include_errors else RAGDocumentStatus.READY,
                # UUID objects, not strings: asyncpg encodes the list as a
                # uuid[] array for the ANY() comparison against the uuid column.
                "ids": list(document_ids),
            },
        )
        return int(getattr(res, "rowcount", 0) or 0)

    # ------------------------------------------------------------------ #
    # Synced-source jobs (audit F001, T6): sync_status IDLE/SYNCING.      #
    # One implementation for Drive folders AND Gmail labels (ADR-262):    #
    # the table is a parameter, validated against an allowlist so the    #
    # interpolation can never carry anything but our two names.          #
    # ------------------------------------------------------------------ #

    async def heartbeat_source(
        self,
        source_id: UUID,
        lease_ttl_s: int,
        *,
        table: str = DRIVE_SOURCE_TABLE,
        worker_id: str | None = None,
    ) -> bool:
        """Renew only a live claimant; an anonymous or expired owner has no authority."""
        scope = current_source_worker()
        if scope is not None:
            expected_table = DRIVE_SOURCE_TABLE if scope.kind == "drive" else MAIL_SOURCE_TABLE
            if table != expected_table or worker_id not in {None, scope.worker_id}:
                raise SourceLeaseLost("Native heartbeat targets a different owner or source kind")
            await require_source_worker(self.db, source_id=source_id)
            worker_id = scope.worker_id
        if worker_id is None:
            raise SourceLeaseLost("Source renewal requires its execution identity")
        validate_source_worker_id(worker_id)
        parameters: dict[str, object] = {
            "ttl": lease_ttl_s,
            "id": str(source_id),
            "syncing": RAGDriveSyncStatus.SYNCING,
            "wid": worker_id,
        }
        res = await self.db.execute(
            text(
                f"UPDATE {source_table(table)} SET "
                "lease_expires_at = clock_timestamp() + (:ttl * interval '1 second'), "
                "heartbeat_at = clock_timestamp() "
                "WHERE id = :id AND sync_status = :syncing AND worker_id = :wid "
                "AND lease_expires_at > clock_timestamp()"
            ),
            parameters,
        )
        await self.db.commit()
        renewed = (getattr(res, "rowcount", 0) or 0) > 0
        if scope is not None and not renewed:
            raise SourceLeaseLost("Native source heartbeat refused")
        return renewed

    async def reclaim_or_fail_source(
        self,
        source_id: UUID,
        lease_ttl_s: int,
        max_attempts: int,
        *,
        table: str = DRIVE_SOURCE_TABLE,
        expected_worker_id: str | None,
        worker_id: str,
    ) -> str:
        """Re-lease a stuck sync for another attempt, or ERROR once exhausted.

        Keeps the source ``SYNCING`` with a fresh lease while attempts remain (so a
        re-sync that crashes again stays recoverable), incrementing ``attempts``;
        dead-letters to ``ERROR`` once ``attempts`` reach the bound. All SET
        expressions read the pre-update ``attempts``, so the decision and the
        increment are consistent. Returns the resulting status.
        """
        if expected_worker_id == worker_id:
            raise ValueError("Recovery requires distinct old and new worker identities")
        if expected_worker_id is not None:
            validate_source_worker_id(expected_worker_id)
        validate_source_worker_id(worker_id)
        parameters: dict[str, object] = {
            "max": max_attempts,
            "error": RAGDriveSyncStatus.ERROR,
            "syncing": RAGDriveSyncStatus.SYNCING,
            "ttl": lease_ttl_s,
            "msg": "recovered from stuck sync lease (worker crash)",
            "id": str(source_id),
            "wid": worker_id,
            "expected": expected_worker_id,
        }
        res = await self.db.execute(
            text(
                f"UPDATE {source_table(table)} SET "
                "sync_status = CASE WHEN attempts >= :max THEN :error ELSE :syncing END, "
                "lease_expires_at = CASE WHEN attempts >= :max THEN NULL "
                "  ELSE clock_timestamp() + (:ttl * interval '1 second') END, "
                "worker_id = CASE WHEN attempts >= :max THEN NULL ELSE :wid END, "
                "heartbeat_at = clock_timestamp(), attempts = attempts + 1, "
                "error_message = :msg "
                "WHERE id = :id AND sync_status = :syncing "
                "AND (lease_expires_at IS NULL OR lease_expires_at <= clock_timestamp()) "
                "AND worker_id IS NOT DISTINCT FROM :expected "
                "RETURNING sync_status"
            ),
            parameters,
        )
        row = res.first()
        await self.db.commit()
        return str(row[0]) if row else "skipped"

    async def fetch_recoverable_sources(
        self, limit: int, *, table: str = DRIVE_SOURCE_TABLE
    ) -> list[UUID]:
        """IDs of sources stuck in SYNCING with an expired/absent lease."""
        res = await self.db.execute(
            text(
                f"SELECT id FROM {source_table(table)} WHERE sync_status = :syncing "
                "AND (lease_expires_at IS NULL OR lease_expires_at <= clock_timestamp()) "
                "ORDER BY last_sync_at NULLS FIRST, id LIMIT :limit FOR UPDATE SKIP LOCKED"
            ),
            {"syncing": RAGDriveSyncStatus.SYNCING, "limit": limit},
        )
        return [row[0] for row in res.fetchall()]
