"""Independent durable file intent and joined physical cleanup for RAG documents."""

import asyncio
from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.orphan_work import OrphanWork
from src.domains.rag_spaces import space_deletion
from src.domains.rag_spaces.document_access import owned_document_path
from src.domains.rag_spaces.document_deletion_cleanup import cleanup_deleted_document_file
from src.domains.rag_spaces.file_models import RAGFileKind
from src.domains.rag_spaces.file_repository import RAGFileRepository, RAGFileTicket
from src.domains.rag_spaces.models import RAGDocument
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import (
    dead_boots,
    note_orphan_work_recovered,
    recover_or_leave,
)
from src.infrastructure.file_transfer import LocalFileRead

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class FileWriteReceipt:
    """The caller of a deferred commit keeps the exact writer needed to reconcile it."""

    ticket: RAGFileTicket | None = None


async def capture_file(filename: str, user_id: UUID, space_id: UUID) -> tuple[str, str | None]:
    """Observe a closed, owned regular file off the event loop; absence stays explicit."""
    path = await asyncio.to_thread(owned_document_path, user_id, space_id, filename)
    if path is None:
        raise ValueError("A RAG file must belong to its exact account and space")
    try:
        reader = await LocalFileRead.async_open(path)
    except FileNotFoundError:
        return filename, None
    try:
        return filename, reader.identity_digest
    finally:
        await reader.close()


async def retire_document_file(db: AsyncSession, document: RAGDocument) -> UUID:
    """Stage retirement beside the row deletion, without committing either side."""
    owner = document.user_id
    if owner is None:
        raise ValueError("System documents do not belong to a personal file tree")
    filename, digest = await capture_file(document.filename, owner, document.space_id)
    return await RAGFileRepository(db).retire(owner, document.space_id, filename, digest)


async def reserve_file(user_id: UUID, space_id: UUID, filename: str) -> RAGFileTicket:
    """Commit an intent before the caller may write, without ending its business transaction."""
    async with get_db_context() as db:
        return await RAGFileRepository(db).reserve(user_id, space_id, filename)


async def observe_file(ticket: RAGFileTicket, digest: str) -> None:
    """A file's closed, stable identity is retained before its candidate leaves the writer."""
    async with get_db_context() as db:
        await RAGFileRepository(db).observe(ticket, digest)


async def abandon_file(ticket: RAGFileTicket) -> None:
    """Retire a joined failed writer; a lost acknowledgement never deletes a published file."""
    async with get_db_context() as db:
        await RAGFileRepository(db).abandon(ticket)


async def close_failed_file(
    db: AsyncSession, ticket: RAGFileTicket, *, unwritten: bool = False
) -> None:
    """Release caller locks before reconciliation; preserve the original failure on refusal.

    A lost commit answer is resolved by the atomic candidate/document publication.
    If rollback or reconciliation itself fails, its durable intent remains visible.
    An exclusive open refused before writing may never retire the preexisting file.
    """
    try:
        await db.rollback()
        async with get_db_context() as cleanup_db:
            repository = RAGFileRepository(cleanup_db)
            if unwritten:
                await repository.publish(ticket)  # Consume the unused reservation, no disk effect.
            else:
                await repository.abandon(ticket)
        if not unwritten:
            await cleanup_retired_files(only_ids=(ticket.id,))
    except Exception as error:
        logger.warning(
            "rag_failed_file_cleanup_pending",
            file_id=str(ticket.id),
            error_type=type(error).__name__,
        )


async def _remove(ticket: RAGFileTicket) -> None:
    """Disk effect and conditional settlement have one owner, including cancellation."""
    if ticket.kind == RAGFileKind.SPACE:
        removed = await space_deletion.cleanup_space_files(ticket.user_id, ticket.space_id)
    else:
        removed = await cleanup_deleted_document_file(
            ticket.user_id,
            ticket.space_id,
            ticket.filename,
            ticket.identity_digest,
            allow_unobserved=ticket.allow_unobserved,
        )
    async with get_db_context() as db:
        await RAGFileRepository(db).settle_removal(ticket, removed=removed)


async def release_dead_file_effects(*, only_ids: Collection[UUID] | None) -> int:
    """Retire, in this cleanup's scope, the paths dead workers left mid-write or mid-removal.

    A worker killed outright never settles its path: a removal it claimed is never
    retried, and a tree is never removed while a child is still owned. Once PostgreSQL
    attests the owner boot gone (ADR-378 amendment 2026-12-04), the operator's transition
    runs for that boot's attested paths in scope — the spaces of ``only_ids``, or every
    path for the maintenance sweep — and this cleanup then removes them. Never raises
    anything but a cancellation.

    Args:
        only_ids: The exact intents this cleanup was asked for; None for all.

    Returns:
        How many paths were retired or dropped.
    """
    return await recover_or_leave(OrphanWork.FILE_WRITES, lambda: _retire_dead(only_ids))


async def _retire_dead(only_ids: Collection[UUID] | None) -> int:
    """Read the boots owning paths in scope; retire the dead ones' in one transaction."""
    async with get_db_context() as db:
        repository = RAGFileRepository(db)
        dead = await dead_boots(db, await repository.attested_effect_boots(only_ids=only_ids))
        if not dead:
            return 0
        retired = await repository.retire_dead_effects(dead, only_ids=only_ids)
    note_orphan_work_recovered(
        OrphanWork.FILE_WRITES,
        count=retired,
        worker_ids=",".join(sorted(str(boot) for boot in dead)),
    )
    return retired


async def cleanup_retired_files(*, only_ids: Collection[UUID] | None = None) -> bool:
    """Join the bounded batch and its settlements, even through repeated cancellation."""
    return await finish_owned_task(asyncio.create_task(_cleanup_retired_files(only_ids)))


async def _cleanup_retired_files(only_ids: Collection[UUID] | None) -> bool:
    """A failed removal waits for the next tick; no effect is mistaken for completion."""
    await release_dead_file_effects(only_ids=only_ids)
    attempted: list[UUID] = []
    for _ in range(settings.rag_job_reaper_batch_size):
        async with get_db_context() as db:
            ticket = await RAGFileRepository(db).claim_removal(
                excluding=attempted, only_ids=only_ids
            )
        if ticket is None:
            break
        attempted.append(ticket.id)
        try:
            await finish_owned_task(asyncio.create_task(_remove(ticket)))
        except Exception as error:
            logger.warning(
                "rag_file_removal_unsettled",
                file_id=str(ticket.id),
                error_type=type(error).__name__,
            )
    async with get_db_context() as db:
        return not await RAGFileRepository(db).has_pending(only_ids)
