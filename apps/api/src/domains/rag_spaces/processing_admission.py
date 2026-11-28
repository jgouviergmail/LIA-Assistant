"""Admit one document job without conflating a revision with a new upload."""

from collections.abc import Awaitable, Callable
from functools import partial
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus
from src.domains.rag_spaces.source_document_lease import renew_source_document
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    current_source_worker,
    is_native_source_worker,
    require_source_worker,
)
from src.domains.rag_spaces.synced_replacement import SyncedReplacement
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


def processing_renewal(
    document_id: UUID, worker_id: str, replacement: SyncedReplacement | None
) -> Callable[[], Awaitable[None]]:
    """Renew every admitted owner, including background uploads and reindexing."""
    if replacement is not None:
        return replacement.renew
    return partial(renew_source_document, document_id, worker_id)


async def _require_source_target(
    db: AsyncSession, document: RAGDocument, user_id: UUID, space_id: UUID
) -> None:
    """Every job names its owner and parent; a native source also names its link."""
    if document.user_id != user_id or document.space_id != space_id:
        raise SourceLeaseLost("Document processing targets another owner or parent")
    scope = current_source_worker()
    if scope is None:
        return
    await require_source_worker(db)
    reference = document.drive_source_id if scope.kind == "drive" else document.mail_source_id
    if (
        document.user_id != scope.actor_id
        or user_id != scope.actor_id
        or document.space_id != scope.space_id
        or space_id != scope.space_id
        or reference != scope.source_id
    ):
        raise SourceLeaseLost("Native processing targets another source document")


async def admit_document(
    db: AsyncSession,
    document: RAGDocument,
    *,
    user_id: UUID,
    space_id: UUID,
    worker_id: str,
    replacement: SyncedReplacement | None,
) -> bool | None:
    """Return ordinary-job ownership, or None when another launcher owns the work.

    A revision has its separate claim and keeps its serving status. A new
    upload claims PENDING atomically; an already claimed upload cannot restart.
    Reindex callers queue their durable intent before using the same admission.
    """
    await _require_source_target(db, document, user_id, space_id)
    if replacement is not None:
        if not await replacement.claim(db):
            return None
        await db.refresh(document)
        return False
    if document.status != RAGDocumentStatus.PENDING:
        return None
    if not await RAGJobsRepository(db).claim_document(
        document.id, worker_id, settings.rag_job_lease_ttl_seconds
    ):
        return None
    # The claim writes SQL directly. Refresh so later ORM updates see its true
    # attempts and status, including the reset at successful publication.
    await db.refresh(document)
    return True


async def pause_processing(document_id: UUID, worker_id: str) -> None:
    """Settle a quota refusal on a short session, separately from provider failures."""
    try:
        async with get_db_context() as db:
            deferred = await RAGJobsRepository(db).defer_document(document_id, worker_id)
    except Exception:
        logger.exception("rag_document_budget_pause_pending", document_id=str(document_id))
        return
    logger.info(
        "rag_document_processing_skipped_usage_limit",
        document_id=str(document_id),
        deferred=deferred,
    )


async def close_processing(
    document_id: UUID,
    worker_id: str,
    replacement: SyncedReplacement | None,
    *,
    admitted: bool,
    published: bool,
    retirement_id: UUID | None,
) -> None:
    """Close a joined worker's resources; a native attempt cannot become an automatic retry."""
    if replacement is not None:
        await replacement.close(published=published, retirement_id=retirement_id)
        return
    if published or not admitted:
        return
    try:
        async with get_db_context() as db:
            await RAGJobsRepository(db).abandon_document(
                document_id,
                1 if is_native_source_worker() else settings.rag_job_max_attempts,
                worker_id=worker_id,
            )
    except Exception:
        logger.exception("rag_document_owner_close_pending", document_id=str(document_id))
