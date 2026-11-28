"""Every source retains old bytes until deletion has a known SQL acknowledgement."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.file_lifecycle import cleanup_retired_files, retire_document_file
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus
from src.domains.rag_spaces.repository import RAGChunkRepository, RAGDocumentRepository
from src.domains.rag_spaces.source_worker_lease import (
    SourceLeaseLost,
    current_source_worker,
    is_native_source_worker,
    require_source_worker,
)


async def lock_synced_document(
    db: AsyncSession,
    document: RAGDocument,
    user_id: UUID,
    space_id: UUID,
    *,
    allow_active: bool = False,
) -> None:
    """Lock the observed owner, parent and version before retiring or replacing it."""
    expected = (document.filename, document.updated_at, document.status)
    current = await db.scalar(
        select(RAGDocument)
        .where(
            RAGDocument.id == document.id,
            RAGDocument.user_id == user_id,
            RAGDocument.space_id == space_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        current is None
        or (current.filename, current.updated_at, current.status) != expected
        or (
            not allow_active
            and (
                current.status
                not in {
                    RAGDocumentStatus.READY,
                    RAGDocumentStatus.ERROR,
                    RAGDocumentStatus.PENDING,
                }
                or (current.status == RAGDocumentStatus.PENDING and current.worker_id is not None)
            )
        )
    ):
        raise SourceLeaseLost("Replacement document changed or has an active processing job")
    scope = current_source_worker()
    if scope is not None:
        reference = current.drive_source_id if scope.kind == "drive" else current.mail_source_id
        if reference is not None and reference != scope.source_id:
            raise SourceLeaseLost("Replacement belongs to another source")


async def discard_synced_document(
    db: AsyncSession, document: RAGDocument, user_id: UUID, space_id: UUID
) -> None:
    """Delete the unchanged row first; retire its exact file only after a known commit."""
    retirement = await stage_synced_document_deletion(
        db, document, user_id, space_id, allow_active=not is_native_source_worker()
    )
    await require_source_worker(db)
    await db.commit()  # Unknown ACK preserves bytes; the caller does not replay or compensate.
    await cleanup_retired_files(only_ids=(retirement,))


async def stage_synced_document_deletion(
    db: AsyncSession,
    document: RAGDocument,
    user_id: UUID,
    space_id: UUID,
    *,
    allow_active: bool = False,
) -> UUID:
    """Retire rows in the caller's transaction, retaining bytes until its whole act commits."""
    await lock_synced_document(db, document, user_id, space_id, allow_active=allow_active)
    await require_source_worker(db)
    retirement = await retire_document_file(db, document)
    await RAGChunkRepository(db).delete_by_document(document.id)
    await RAGDocumentRepository(db).delete(document)
    return retirement
