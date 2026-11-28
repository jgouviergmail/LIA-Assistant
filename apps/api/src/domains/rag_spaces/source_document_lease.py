"""Every document job owns a live claim, independently of an optional source claim."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    current_source_worker,
    require_source_worker,
)
from src.infrastructure.database.session import get_db_context


async def require_source_document(db: AsyncSession, document_id: UUID, worker_id: str) -> None:
    """Lock a live document owner, adding the native source's exact scope when present."""
    scope = current_source_worker()
    await require_source_worker(db)
    query = select(RAGDocument.id).where(
        RAGDocument.id == document_id,
        RAGDocument.status == RAGDocumentStatus.PROCESSING,
        RAGDocument.worker_id == worker_id,
        RAGDocument.lease_expires_at > func.clock_timestamp(),
    )
    if scope is not None:
        reference = (
            RAGDocument.drive_source_id if scope.kind == "drive" else RAGDocument.mail_source_id
        )
        query = query.where(
            RAGDocument.user_id == scope.actor_id,
            RAGDocument.space_id == scope.space_id,
            reference == scope.source_id,
        )
    owned = await db.scalar(query.with_for_update())
    if owned is None:
        raise SourceLeaseLost("Document claim expired or changed owner")


async def renew_source_document(document_id: UUID, worker_id: str) -> None:
    """Renew on an independent short session, refusing expiry or ownership changes."""
    async with get_db_context() as db:
        await require_source_document(db, document_id, worker_id)
        if not await RAGJobsRepository(db).heartbeat_document(
            document_id, worker_id, settings.rag_job_lease_ttl_seconds
        ):
            raise SourceLeaseLost("Native document renewal refused")
