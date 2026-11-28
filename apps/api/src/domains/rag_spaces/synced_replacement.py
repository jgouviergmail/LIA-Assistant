"""Build a synced revision beside the serving copy, then publish under its claim.

The source is the durable job: after interruption a background source reads it
again, while a native source requires fresh consent. Its document keeps its
identity, original and indexed passages until the new revision is complete.
No document reaper may publish an incomplete revision on its own.
"""

import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import structlog
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces.file_lifecycle import cleanup_retired_files
from src.domains.rag_spaces.file_repository import RAGFileRepository, RAGFileTicket
from src.domains.rag_spaces.models import RAGDocument
from src.domains.rag_spaces.source_worker_lease import SourceLeaseLost, require_source_worker
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


def _candidate_of(worker_id: str) -> str | None:
    """Read the two UUIDs our revision claim stores; an older/foreign token stays unknown."""
    match = re.fullmatch(r"([0-9a-f]{32})[0-9a-f]{32}", worker_id)
    return match.group(1) if match else None


@dataclass(frozen=True, slots=True)
class SyncedReplacement:
    """The revision a source staged, bound to the exact copy it observed.

    Attributes:
        document_id: Stable identity of the serving document.
        user_id: Its owner.
        space_id: Its parent.
        previous_filename: Original retained until the publication commit is acknowledged.
        previous_updated_at: Optimistic version read by the source.
        previous_status: Serving status, unchanged during extraction and embedding.
        previous_digest: Identity of the old file, for exact post-commit cleanup.
        filename: New, uniquely named file.
        file_digest: Identity of that staged file, for aborted-work cleanup.
        values: Validated source and file metadata to publish with the chunks.
        file_ticket: Durable ownership of the unpublished file.
        claim_token: Unique launcher identity, never a process-wide identity.
    """

    document_id: UUID
    user_id: UUID
    space_id: UUID
    previous_filename: str
    previous_updated_at: datetime
    previous_status: str
    previous_digest: str | None
    filename: str
    file_digest: str | None
    values: dict[str, object]
    file_ticket: RAGFileTicket
    claim_token: UUID = field(default_factory=uuid4)

    @property
    def worker_id(self) -> str:
        """Name both the exact candidate and launcher within the existing 64-character column."""
        return self.file_ticket.id.hex + self.claim_token.hex

    def fresh_claim(self) -> SyncedReplacement:
        """Each launcher gets its own token, including two launches of the same staged bytes."""
        return replace(self, claim_token=uuid4())

    async def claim(self, db: AsyncSession) -> bool:
        """Claim this exact revision without withdrawing its searchable predecessor."""
        await require_source_worker(db)
        claimed = await db.scalar(
            update(RAGDocument)
            .where(
                RAGDocument.id == self.document_id,
                RAGDocument.user_id == self.user_id,
                RAGDocument.space_id == self.space_id,
                RAGDocument.filename == self.previous_filename,
                RAGDocument.updated_at == self.previous_updated_at,
                RAGDocument.status == self.previous_status,
                or_(
                    RAGDocument.worker_id.is_(None),
                    RAGDocument.lease_expires_at <= func.clock_timestamp(),
                ),
            )
            .values(
                worker_id=self.worker_id,
                lease_expires_at=func.clock_timestamp()
                + timedelta(seconds=settings.rag_job_lease_ttl_seconds),
                heartbeat_at=func.clock_timestamp(),
                updated_at=RAGDocument.updated_at,
            )
            .returning(RAGDocument.id)
            .execution_options(synchronize_session=False)
        )
        if claimed is not None and not await RAGFileRepository(db).lock_writer(self.file_ticket):
            await db.rollback()
            return False
        await db.commit()
        return claimed is not None

    async def require(self, db: AsyncSession) -> None:
        """Fence publication with a live owner and the unchanged source destination."""
        await require_source_worker(db)
        owned = await db.scalar(
            select(RAGDocument.id)
            .where(
                RAGDocument.id == self.document_id,
                RAGDocument.user_id == self.user_id,
                RAGDocument.space_id == self.space_id,
                RAGDocument.filename == self.previous_filename,
                RAGDocument.updated_at == self.previous_updated_at,
                RAGDocument.status == self.previous_status,
                RAGDocument.worker_id == self.worker_id,
                RAGDocument.lease_expires_at > func.clock_timestamp(),
            )
            .with_for_update()
        )
        if owned is None:
            raise SourceLeaseLost("Synced revision lost its document claim")

    async def renew(self) -> None:
        """Renew on a short independent session; an expired claim is never reacquired."""
        async with get_db_context() as db:
            await self.require(db)
            await db.execute(
                update(RAGDocument)
                .where(RAGDocument.id == self.document_id, RAGDocument.worker_id == self.worker_id)
                .values(
                    lease_expires_at=func.clock_timestamp()
                    + timedelta(seconds=settings.rag_job_lease_ttl_seconds),
                    heartbeat_at=func.clock_timestamp(),
                    updated_at=RAGDocument.updated_at,
                )
            )

    async def publish_file(self, db: AsyncSession) -> UUID:
        """Consume the durable candidate at the document/chunk publication commit point."""
        repository = RAGFileRepository(db)
        await repository.publish(self.file_ticket)
        return await repository.retire(
            self.user_id, self.space_id, self.previous_filename, self.previous_digest
        )

    async def _close_claim(self, *, abandon_unpublished: bool) -> bool:
        """Close the claim and unused file together; a successor retains its candidate."""
        async with get_db_context() as db:
            document = await db.scalar(
                select(RAGDocument).where(RAGDocument.id == self.document_id).with_for_update()
            )
            if (
                document is not None
                and document.worker_id is not None
                and document.worker_id != self.worker_id
            ):
                successor = _candidate_of(document.worker_id)
                if successor is None or successor == self.file_ticket.id.hex:
                    return False
            await db.execute(
                update(RAGDocument)
                .where(RAGDocument.id == self.document_id, RAGDocument.worker_id == self.worker_id)
                .values(
                    worker_id=None,
                    lease_expires_at=None,
                    heartbeat_at=None,
                    updated_at=RAGDocument.updated_at,
                )
            )
            if abandon_unpublished:
                await RAGFileRepository(db).abandon(self.file_ticket)
            return True

    async def close(self, *, published: bool, retirement_id: UUID | None) -> None:
        """Join release and known file retirement without changing an acknowledged result."""
        try:
            closed = await self._close_claim(abandon_unpublished=not published)
        except Exception:
            logger.exception("rag_revision_release_pending", document_id=str(self.document_id))
            return
        if not closed:
            return
        try:
            identity = retirement_id if published else self.file_ticket.id
            if identity is not None:
                await cleanup_retired_files(only_ids=(identity,))
        except Exception:
            logger.exception("rag_revision_cleanup_pending", document_id=str(self.document_id))
