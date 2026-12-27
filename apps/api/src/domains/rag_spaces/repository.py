"""
RAG Spaces repositories.

Provides data access for RAG spaces, documents, and vector chunks.
Inherits from BaseRepository for standard CRUD operations.

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

import asyncio
from collections.abc import Collection, Sequence
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import case, cast, delete, func, literal_column, or_, select, update
from sqlalchemy.exc import MultipleResultsFound
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, selectinload

from src.core.repository import BaseRepository
from src.core.sql_search import LIKE_ESCAPE, escape_like
from src.domains.rag_spaces.lexical_terms import lexeme_literals
from src.domains.rag_spaces.mail_provenance import HEADER_OPENING_SQL
from src.domains.rag_spaces.models import (
    RAGChunk,
    RAGDocument,
    RAGDocumentSourceType,
    RAGDocumentStatus,
    RAGDriveSource,
    RAGMailSource,
    RAGSpace,
)
from src.domains.rag_spaces.source_worker_lease import require_source_worker
from src.domains.rag_spaces.space_mutation import lock_owned_space
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


class RAGSpaceRepository(BaseRepository[RAGSpace]):
    """Repository for RAG Space model with user-scoped queries.

    Note: RAGSpace.is_active is a business toggle (not soft-delete), so we
    override get_by_id to always include inactive spaces. Use
    get_active_for_user() when only active spaces are needed.
    """

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, RAGSpace)

    async def get_by_id_for_owner_update(self, space_id: UUID, user_id: UUID) -> RAGSpace | None:
        return await lock_owned_space(self.db, user_id, space_id)

    async def get_by_id(self, id: UUID, include_inactive: bool = True) -> RAGSpace | None:
        """Get space by ID, including inactive spaces by default."""
        return await super().get_by_id(id, include_inactive=include_inactive)

    async def get_all(
        self,
        include_inactive: bool = True,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[RAGSpace]:
        """Get all spaces, including inactive by default (is_active is a business toggle)."""
        return await super().get_all(include_inactive=include_inactive, limit=limit, offset=offset)

    async def count(self, include_inactive: bool = True) -> int:
        """Count all spaces, including inactive by default."""
        return await super().count(include_inactive=include_inactive)

    async def get_all_for_user(self, user_id: UUID) -> list[RAGSpace]:
        """Get all spaces for a user, ordered by creation date."""
        stmt = (
            select(RAGSpace).where(RAGSpace.user_id == user_id).order_by(RAGSpace.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def count_for_user(self, user_id: UUID) -> int:
        """Count total spaces for a user."""
        stmt = select(func.count(RAGSpace.id)).where(RAGSpace.user_id == user_id)
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def get_active_for_user(
        self, user_id: UUID, *, only_ids: frozenset[UUID] | None = None
    ) -> list[RAGSpace]:
        """Get active owned spaces, bounded by an explicitly selected scope when present."""
        stmt = (
            select(RAGSpace)
            .where(RAGSpace.user_id == user_id, RAGSpace.is_active.is_(True))
            .order_by(RAGSpace.name)
        )
        if only_ids is not None:
            stmt = stmt.where(RAGSpace.id.in_(only_ids))
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_active_space_ids_for_user(self, user_id: UUID) -> list[UUID]:
        """Get IDs of all active spaces for a user (lightweight query)."""
        stmt = select(RAGSpace.id).where(RAGSpace.user_id == user_id, RAGSpace.is_active.is_(True))
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_name_for_user(self, user_id: UUID, name: str) -> RAGSpace | None:
        """Get a space by name for a user (unique constraint check)."""
        stmt = select(RAGSpace).where(
            RAGSpace.user_id == user_id,
            RAGSpace.name == name,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_kind_for_user(self, user_id: UUID, kind: str) -> RAGSpace | None:
        """The space another domain manages by ROLE (``kind``), whatever its name (ADR-258)."""
        stmt = select(RAGSpace).where(RAGSpace.user_id == user_id, RAGSpace.kind == kind)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    # ========================================================================
    # System Spaces
    # ========================================================================

    async def get_system_spaces(self) -> list[RAGSpace]:
        """Get all system spaces, ordered by name."""
        stmt = select(RAGSpace).where(RAGSpace.is_system.is_(True)).order_by(RAGSpace.name)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_active_system_spaces(self) -> list[RAGSpace]:
        """Get all active system spaces."""
        stmt = (
            select(RAGSpace)
            .where(RAGSpace.is_system.is_(True), RAGSpace.is_active.is_(True))
            .order_by(RAGSpace.name)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_system_space_by_name(self, name: str) -> RAGSpace | None:
        """Get a system space by name."""
        stmt = select(RAGSpace).where(
            RAGSpace.is_system.is_(True),
            RAGSpace.name == name,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def claim_system_space_for_reindex(self, space_id: UUID) -> RAGSpace | None:
        """Lock a system row briefly to admit a rebuild owner, or decline.

        ``SystemIndexClaim.take`` records the owner and its deadline while this
        lock is held, then commits before any provider call. The lease, not this
        transaction, owns the long-running build. Concurrent admission returns
        None immediately instead of waiting (ADR-162).

        ``populate_existing`` is what makes this correct rather than merely
        exclusive: the caller has already read this row, so without it SQLAlchemy
        would hand back the identity-mapped instance and its *stale*
        ``content_hash``, and a loser of the race would re-index over the
        winner's fresh work.

        Args:
            space_id: System space to claim.

        Returns:
            The locked space with freshly loaded columns, or None when another
            transaction holds it.
        """
        stmt = (
            select(RAGSpace)
            .where(RAGSpace.id == space_id, RAGSpace.is_system.is_(True))
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    # ========================================================================
    # Generational continuity (AC-001)
    # ========================================================================

    async def get_serving_model(self, space_id: UUID) -> str | None:
        """Return a space's served embedding generation (NULL in steady state).

        Lightweight scalar read used by ``process_document`` to decide whether a
        reprocess must keep the stable generation side by side (reindex) or
        replace every chunk (normal upload).
        """
        stmt = select(RAGSpace.serving_embedding_model).where(RAGSpace.id == space_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def pin_serving_for_spaces(self, space_ids: list[UUID], model: str) -> int:
        """Pin ``serving_embedding_model`` for the given spaces (reindex start).

        Only pins spaces that are NOT already pinned to some generation, so a
        crash/restart mid-reindex re-run never clobbers an in-flight pin. Runs in
        the CALLER's transaction (committed with the reindex-intent setup).
        Returns the number of rows pinned.
        """
        if not space_ids:
            return 0
        stmt = (
            update(RAGSpace)
            .where(
                RAGSpace.id.in_(space_ids),
                RAGSpace.serving_embedding_model.is_(None),
            )
            .values(serving_embedding_model=model)
        )
        result = await self.db.execute(stmt)
        return int(getattr(result, "rowcount", 0) or 0)

    async def set_serving_model(self, space_id: UUID, model: str | None) -> None:
        """Set (or clear, with None) a single space's served generation.

        Used by the atomic per-space flip: the caller sets the NEW generation and
        deletes the OLD chunks in the SAME transaction.
        """
        stmt = update(RAGSpace).where(RAGSpace.id == space_id).values(serving_embedding_model=model)
        await self.db.execute(stmt)

    async def get_pinned_space_ids(self) -> list[tuple[UUID, str]]:
        """Return ``(space_id, serving_model)`` for every currently-pinned space.

        Drives the post-build flip pass and lets a restart resume flipping spaces
        pinned by an earlier reindex run.
        """
        stmt = select(RAGSpace.id, RAGSpace.serving_embedding_model).where(
            RAGSpace.serving_embedding_model.is_not(None)
        )
        result = await self.db.execute(stmt)
        return [(row[0], row[1]) for row in result.all()]


class RAGDriveSourceRepository(BaseRepository[RAGDriveSource]):
    """Repository for RAG Drive Source model with space-scoped queries."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, RAGDriveSource)

    async def update(self, instance: RAGDriveSource, data: dict[str, object]) -> RAGDriveSource:
        await require_source_worker(self.db, source_id=instance.id, kind="drive")
        return await super().update(instance, data)

    async def get_all_for_space(self, space_id: UUID) -> list[RAGDriveSource]:
        """Get all Drive sources for a space, ordered by creation date descending."""
        stmt = (
            select(RAGDriveSource)
            .where(RAGDriveSource.space_id == space_id)
            .order_by(RAGDriveSource.created_at.desc())
            .execution_options(populate_existing=True)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_all_for_user(self, user_id: UUID) -> list[RAGDriveSource]:
        """Every Drive source the user linked, across spaces (ADR-261 push reindex)."""
        stmt = select(RAGDriveSource).where(RAGDriveSource.user_id == user_id)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id_and_space(
        self, source_id: UUID, space_id: UUID, *, for_update: bool = False
    ) -> RAGDriveSource | None:
        """Get a Drive source by ID scoped to a specific space."""
        stmt = select(RAGDriveSource).where(
            RAGDriveSource.id == source_id,
            RAGDriveSource.space_id == space_id,
        )
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def count_for_space(self, space_id: UUID) -> int:
        """Count Drive sources in a space."""
        stmt = select(func.count(RAGDriveSource.id)).where(RAGDriveSource.space_id == space_id)
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def exists_for_space_and_folder(self, space_id: UUID, folder_id: str) -> bool:
        """Check whether a Drive folder is already linked to a space."""
        stmt = select(func.count(RAGDriveSource.id)).where(
            RAGDriveSource.space_id == space_id,
            RAGDriveSource.folder_id == folder_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one() > 0


class RAGMailSourceRepository(BaseRepository[RAGMailSource]):
    """Repository for the Gmail label sources of a space (ADR-262)."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, RAGMailSource)

    async def update(self, instance: RAGMailSource, data: dict[str, object]) -> RAGMailSource:
        await require_source_worker(self.db, source_id=instance.id, kind="mail")
        return await super().update(instance, data)

    async def get_all_for_space(self, space_id: UUID) -> list[RAGMailSource]:
        """Every label source of a space, newest first."""
        stmt = (
            select(RAGMailSource)
            .where(RAGMailSource.space_id == space_id)
            .order_by(RAGMailSource.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_all_for_user(self, user_id: UUID) -> list[RAGMailSource]:
        """Every label source the user linked, across spaces (push-driven indexing)."""
        stmt = select(RAGMailSource).where(RAGMailSource.user_id == user_id)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id_and_space(
        self, source_id: UUID, space_id: UUID, *, for_update: bool = False
    ) -> RAGMailSource | None:
        """A label source by id, scoped to its space (ownership is the space's)."""
        stmt = select(RAGMailSource).where(
            RAGMailSource.id == source_id,
            RAGMailSource.space_id == space_id,
        )
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def count_for_space(self, space_id: UUID) -> int:
        """Number of label sources in a space."""
        stmt = select(func.count(RAGMailSource.id)).where(RAGMailSource.space_id == space_id)
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def exists_for_space_and_label(self, space_id: UUID, label_id: str) -> bool:
        """Whether a label is already linked to a space."""
        stmt = select(func.count(RAGMailSource.id)).where(
            RAGMailSource.space_id == space_id,
            RAGMailSource.label_id == label_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one() > 0


class RAGDocumentRepository(BaseRepository[RAGDocument]):
    """Repository for RAG Document model with space-scoped queries."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, RAGDocument)

    async def get_all_for_space(self, space_id: UUID) -> list[RAGDocument]:
        """Get all documents in a space, ordered by creation date."""
        stmt = (
            select(RAGDocument)
            .where(RAGDocument.space_id == space_id)
            .order_by(RAGDocument.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def count_for_space(self, space_id: UUID) -> int:
        """Count documents in a space."""
        stmt = select(func.count(RAGDocument.id)).where(RAGDocument.space_id == space_id)
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def get_total_size_for_space(self, space_id: UUID) -> int:
        """Get total file size in bytes for all documents in a space."""
        stmt = select(func.coalesce(func.sum(RAGDocument.file_size), 0)).where(
            RAGDocument.space_id == space_id
        )
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def search_ready_for_user(
        self,
        user_id: UUID,
        *,
        needle: str | None,
        limit: int,
        offset: int,
        space_id: UUID | None = None,
    ) -> tuple[list[RAGDocument], int]:
        """The ``ready`` documents of EVERY space of one account — active or not.

        What the composer's « + » offers: a document whose extraction is proven,
        in any space the person owns (a paused space included; a system space
        belongs to nobody and is never listed), optionally narrowed to ONE of
        those spaces and by a name needle whose LIKE wildcards are escaped — a
        space of another account narrows to nothing. The page and the EXACT
        total come from one filtered statement (ADR-185); the order ends on the
        primary key so a page is stable.

        Args:
            user_id: The account.
            needle: A fragment of the display name, or None.
            limit: Page size.
            offset: Page start.
            space_id: One of the account's spaces, or None for all of them.

        Returns:
            ``(rows, total)``; each row carries its ``space`` loaded.
        """
        filters = [
            RAGDocument.user_id == user_id,
            RAGDocument.status == RAGDocumentStatus.READY,
            RAGSpace.user_id == user_id,
            RAGSpace.is_system.is_(False),
        ]
        if space_id is not None:
            filters.append(RAGDocument.space_id == space_id)
        if needle:
            filters.append(
                RAGDocument.original_filename.ilike(f"%{escape_like(needle)}%", escape=LIKE_ESCAPE)
            )
        base = select(RAGDocument).join(RAGSpace, RAGSpace.id == RAGDocument.space_id)
        total = await self.db.execute(
            select(func.count()).select_from(base.where(*filters).subquery())
        )
        rows = await self.db.execute(
            base.where(*filters)
            .options(selectinload(RAGDocument.space))
            .order_by(RAGDocument.created_at.desc(), RAGDocument.id.desc())
            .limit(limit)
            .offset(offset)
            .execution_options(populate_existing=True)
        )
        return list(rows.scalars().all()), total.scalar_one()

    async def count_ready_for_space(self, space_id: UUID) -> int:
        """Count documents with status 'ready' in a space."""
        stmt = select(func.count(RAGDocument.id)).where(
            RAGDocument.space_id == space_id,
            RAGDocument.status == RAGDocumentStatus.READY,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def get_all_for_reindex(self) -> list[RAGDocument]:
        """Get all user documents that need reindexing.

        Excludes system space documents (managed by SystemSpaceIndexer).
        """
        stmt = (
            select(RAGDocument)
            .join(RAGSpace, RAGDocument.space_id == RAGSpace.id)
            .where(RAGSpace.is_system.is_(False))
            .order_by(RAGDocument.created_at, RAGDocument.id)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def count_space_docs_not_on_generation(self, space_id: UUID, target_model: str) -> int:
        """Count a space's documents NOT fully rebuilt onto ``target_model`` (AC-001).

        A space is ready for the generational flip only when this returns 0 —
        every document is READY and stamped with the target embedding model. A
        non-zero count means at least one document is still mid-rebuild
        (PENDING/PROCESSING) or failed (kept on the old generation), so the space
        stays pinned on the stable generation until the reaper finishes it.
        """
        stmt = select(func.count(RAGDocument.id)).where(
            RAGDocument.space_id == space_id,
            or_(
                RAGDocument.status != RAGDocumentStatus.READY,
                RAGDocument.embedding_model.is_(None),
                RAGDocument.embedding_model != target_model,
            ),
        )
        result = await self.db.execute(stmt)
        return int(result.scalar_one())

    async def get_space_stats(self, space_id: UUID) -> dict:
        """Get aggregated stats for a space (document_count, total_size, ready_count)."""
        stmt = select(
            func.count(RAGDocument.id).label("document_count"),
            func.coalesce(func.sum(RAGDocument.file_size), 0).label("total_size"),
            func.coalesce(
                func.sum(
                    case(
                        (RAGDocument.status == RAGDocumentStatus.READY, 1),
                        else_=0,
                    )
                ),
                0,
            ).label("ready_document_count"),
        ).where(RAGDocument.space_id == space_id)
        result = await self.db.execute(stmt)
        row = result.one()
        return {
            "document_count": row.document_count,
            "total_size": row.total_size,
            "ready_document_count": row.ready_document_count,
        }

    async def get_drive_documents_for_source(self, drive_source_id: UUID) -> list[RAGDocument]:
        """Get all documents originating from a specific Drive source."""
        stmt = (
            select(RAGDocument)
            .where(RAGDocument.drive_source_id == drive_source_id)
            .order_by(RAGDocument.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_drive_file_id(self, space_id: UUID, drive_file_id: str) -> RAGDocument | None:
        """Get a document by the ID of its file on its drive, within a space."""
        stmt = select(RAGDocument).where(
            RAGDocument.space_id == space_id,
            RAGDocument.drive_file_id == drive_file_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_drive_file_ids(
        self, space_id: UUID, file_ids: Sequence[str]
    ) -> dict[str, RAGDocument]:
        """Read currentness for one provider page in one space-scoped query.

        Duplicate identities retain the single-item lookup's explicit refusal;
        a mapping must never silently choose an arbitrary document.
        """
        if not file_ids:
            return {}
        rows = await self.db.scalars(
            select(RAGDocument).where(
                RAGDocument.space_id == space_id, RAGDocument.drive_file_id.in_(file_ids)
            )
        )
        indexed: dict[str, RAGDocument] = {}
        for document in rows:
            identity = document.drive_file_id
            if identity is None or identity in indexed:
                raise MultipleResultsFound("Ambiguous Drive document identity")
            indexed[identity] = document
        return indexed

    async def get_drive_file_ids_for_source(self, drive_source_id: UUID) -> set[str]:
        """Get all Drive file IDs already ingested for a given source."""
        stmt = select(RAGDocument.drive_file_id).where(
            RAGDocument.drive_source_id == drive_source_id,
            RAGDocument.drive_file_id.is_not(None),
        )
        result = await self.db.execute(stmt)
        return {row[0] for row in result.all()}

    async def get_mail_documents_for_source(self, mail_source_id: UUID) -> list[RAGDocument]:
        """Every document a label source rendered (ADR-262)."""
        stmt = (
            select(RAGDocument)
            .where(RAGDocument.mail_source_id == mail_source_id)
            .order_by(RAGDocument.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_mail_thread_id(self, space_id: UUID, thread_id: str) -> RAGDocument | None:
        """The document rendering a Gmail thread within a space, if any."""
        stmt = select(RAGDocument).where(
            RAGDocument.space_id == space_id,
            RAGDocument.mail_thread_id == thread_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def count_ready_drive_documents(self, drive_source_id: UUID) -> int:
        """Exact number of READY documents a linked folder holds (the count it shows)."""
        stmt = select(func.count(RAGDocument.id)).where(
            RAGDocument.drive_source_id == drive_source_id,
            RAGDocument.status == RAGDocumentStatus.READY,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def count_ready_mail_documents(self, mail_source_id: UUID) -> int:
        """Exact number of READY documents a label source holds (the count it shows)."""
        stmt = select(func.count(RAGDocument.id)).where(
            RAGDocument.mail_source_id == mail_source_id,
            RAGDocument.status == RAGDocumentStatus.READY,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def get_mail_thread_ids_for_source(self, mail_source_id: UUID) -> set[str]:
        """Every thread id a label source already rendered."""
        stmt = select(RAGDocument.mail_thread_id).where(
            RAGDocument.mail_source_id == mail_source_id,
            RAGDocument.mail_thread_id.is_not(None),
        )
        result = await self.db.execute(stmt)
        return {row[0] for row in result.all()}


class RAGChunkRepository(BaseRepository[RAGChunk]):
    """Repository for RAG Chunk model with vector search capabilities."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, RAGChunk)

    async def mail_document_ids(self, document_ids: Collection[UUID]) -> set[UUID]:
        """Which of these documents are followed mail threads (ADR-262).

        Args:
            document_ids: The documents of the search's candidate passages.

        Returns:
            Those whose source is a mail label.
        """
        if not document_ids:
            return set()
        rows = await self.db.scalars(
            select(RAGDocument.id).where(
                RAGDocument.id.in_(list(document_ids)),
                RAGDocument.source_type == RAGDocumentSourceType.MAIL,
            )
        )
        return set(rows.all())

    async def header_passages(
        self, document_ids: Collection[UUID], embedding_model: str
    ) -> dict[UUID, list[tuple[int, str]]]:
        """The passages of these threads that carry a message header, in document order.

        Selected by the header's opening (``mail_provenance.HEADER_OPENING_SQL``); the
        provenance of a passage is derived from them at reading
        (``mail_provenance.governing_header``, ADR-262 amendment 2026-12-21).

        Args:
            document_ids: Followed mail threads.
            embedding_model: The generation the candidate passages belong to.

        Returns:
            Per document, its header-carrying passages as ``(chunk_index, content)``.
        """
        if not document_ids:
            return {}
        rows = await self.db.execute(
            select(RAGChunk.document_id, RAGChunk.chunk_index, RAGChunk.content)
            .where(
                RAGChunk.document_id.in_(list(document_ids)),
                RAGChunk.embedding_model == embedding_model,
                RAGChunk.content.regexp_match(HEADER_OPENING_SQL),
            )
            .order_by(RAGChunk.document_id, RAGChunk.chunk_index)
        )
        found: dict[UUID, list[tuple[int, str]]] = {}
        for document_id, index, content in rows.all():
            found.setdefault(document_id, []).append((index, content))
        return found

    async def search_by_similarity(
        self,
        user_id: UUID | None,
        space_ids: list[UUID],
        query_embedding: list[float],
        limit: int = 10,
        embedding_model: str | None = None,
    ) -> list[tuple[RAGChunk, float]]:
        """
        Search chunks by cosine similarity via pgvector.

        Returns chunks with their similarity score (higher = more similar, range [0, 1]).
        Internally converts cosine distance (lower = closer) to similarity (1 - distance).
        A chunk comes back without its vector: a search reads its words and its place,
        and parsing 1,536 numbers a row was more than half of this read (measured
        2026-12-24: thirty chunks in 43 ms with them, 19 without).

        Args:
            user_id: User ID for user-owned chunks, or None for system chunks.
            space_ids: Space IDs to search within.
            query_embedding: Query vector.
            limit: Maximum results to return.
            embedding_model: When set, restrict to chunks of this embedding
                generation (AC-001 generational continuity). The caller MUST have
                produced ``query_embedding`` with the SAME model — comparing a
                query vector of one generation against chunks of another is
                cosine-meaningless. None searches every generation (steady state).
        """
        if not space_ids:
            return []

        dimensions = len(query_embedding)
        cosine_distance = cast(RAGChunk.embedding, Vector(dimensions)).cosine_distance(
            query_embedding
        )
        user_filter = RAGChunk.user_id.is_(None) if user_id is None else RAGChunk.user_id == user_id
        conditions = [
            user_filter,
            RAGChunk.space_id.in_(space_ids),
            func.vector_dims(RAGChunk.embedding) == literal_column(str(dimensions)),
        ]
        if embedding_model is not None:
            conditions.append(RAGChunk.embedding_model == embedding_model)
        stmt = (
            select(RAGChunk, cosine_distance.label("distance"))
            .options(defer(RAGChunk.embedding, raiseload=True))
            .where(*conditions)
            .order_by(cosine_distance)
            .limit(limit)
        )
        rows = (await self.db.execute(stmt)).all()
        if len(rows) < limit:
            # HNSW applies ownership/generation filters AFTER its bounded scan.
            # Shadow vectors or another account can exhaust that scan without
            # exhausting this corpus. An exact filtered ordering (+0 prevents
            # the ANN order-by path) proves a short result, on the same snapshot.
            exact = stmt.order_by(None).order_by(cosine_distance + 0, RAGChunk.id)
            rows = (await self.db.execute(exact)).all()
        # Convert distance to similarity score: 1 - distance (clamped to [0, 1])
        return [(row[0], max(0.0, 1.0 - float(row[1]))) for row in rows]

    async def similarity_of(
        self, chunk_ids: Sequence[UUID], query_embedding: list[float], embedding_model: str
    ) -> list[tuple[RAGChunk, float]]:
        """These passages of one generation with their cosine similarity to a query.

        The lexical candidates of a reranked search (``rag_spaces/jev_rerank``): passages
        the lexical road found that the semantic one did not admit, scored as it scores.

        Args:
            chunk_ids: The passages, already scoped to the searcher's spaces.
            query_embedding: The query vector of that generation.
            embedding_model: The generation's model (the vector is comparable only there).

        Returns:
            Each passage found, without its vector (``search_by_similarity``), with its
            similarity in [0, 1], in no particular order.
        """
        if not chunk_ids:
            return []
        dimensions = len(query_embedding)
        distance = cast(RAGChunk.embedding, Vector(dimensions)).cosine_distance(query_embedding)
        rows = (
            await self.db.execute(
                select(RAGChunk, distance.label("distance"))
                .options(defer(RAGChunk.embedding, raiseload=True))
                .where(
                    RAGChunk.id.in_(list(chunk_ids)),
                    RAGChunk.embedding_model == embedding_model,
                    func.vector_dims(RAGChunk.embedding) == literal_column(str(dimensions)),
                )
            )
        ).all()
        return [(row[0], max(0.0, 1.0 - float(row[1]))) for row in rows]

    async def delete_by_document(self, document_id: UUID) -> int:
        """Bulk delete all chunks for a document. Returns count deleted."""
        stmt = delete(RAGChunk).where(RAGChunk.document_id == document_id)
        result = await self.db.execute(stmt)
        count = getattr(result, "rowcount", 0) or 0
        logger.debug(
            "rag_chunks_deleted_by_document",
            document_id=str(document_id),
            count=count,
        )
        return int(count)

    async def move_to_space(self, document_id: UUID, space_id: UUID) -> int:
        """Point every chunk of a document at another space (ADR-259).

        The chunk carries ``space_id`` denormalized for retrieval, so a moved
        document must carry its chunks along or retrieval keeps answering from
        the old space.

        Args:
            document_id: The document whose chunks move.
            space_id: The destination space.

        Returns:
            The number of chunks updated.
        """
        result = await self.db.execute(
            update(RAGChunk).where(RAGChunk.document_id == document_id).values(space_id=space_id)
        )
        return int(getattr(result, "rowcount", 0) or 0)

    async def delete_by_space(self, space_id: UUID) -> int:
        """Bulk delete all chunks for a space. Returns count deleted."""
        stmt = delete(RAGChunk).where(RAGChunk.space_id == space_id)
        result = await self.db.execute(stmt)
        count = getattr(result, "rowcount", 0) or 0
        logger.debug(
            "rag_chunks_deleted_by_space",
            space_id=str(space_id),
            count=count,
        )
        return int(count)

    async def delete_by_document_and_model(
        self, document_id: UUID, embedding_model: str, embedding_dimensions: int | None = None
    ) -> int:
        """Delete only one generation's chunks for a document (AC-001 side-by-side).

        During a same-dimension reindex the document keeps its stable (serving)
        generation while the target generation is (re)built. Replacing only the
        TARGET generation makes the rebuild idempotent — a retried document does
        not accumulate duplicate new-generation chunks — without ever touching
        the still-served old generation. Returns the count deleted.
        """
        stmt = delete(RAGChunk).where(
            RAGChunk.document_id == document_id,
            RAGChunk.embedding_model == embedding_model,
        )
        if embedding_dimensions is not None:
            stmt = stmt.where(func.vector_dims(RAGChunk.embedding) == embedding_dimensions)
        result = await self.db.execute(stmt)
        count = getattr(result, "rowcount", 0) or 0
        logger.debug(
            "rag_chunks_deleted_by_document_and_model",
            document_id=str(document_id),
            embedding_model=embedding_model,
            count=count,
        )
        return int(count)

    async def passages_of(self, document_id: UUID, embedding_model: str | None) -> list[str]:
        """The stored passages of one generation of a document, in their reading order.

        What a document whose original is gone can still be re-embedded from
        (ADR-395): the search reads these very texts, so encoding them again
        under a new model keeps the document searchable without its file.

        Args:
            document_id: The document.
            embedding_model: The generation to read (the document's own); None
                reads none — a document never indexed has no passage to reuse.

        Returns:
            The passages ordered by ``chunk_index``, empty when there is none.
        """
        if embedding_model is None:
            return []
        rows = await self.db.scalars(
            select(RAGChunk.content)
            .where(
                RAGChunk.document_id == document_id,
                RAGChunk.embedding_model == embedding_model,
            )
            .order_by(RAGChunk.chunk_index, RAGChunk.id)
        )
        return list(rows)

    async def delete_by_space_and_model(self, space_id: UUID, embedding_model: str) -> int:
        """Delete one generation's chunks for a space (AC-001 post-flip cleanup).

        Called AFTER the space's serving pointer has flipped to the new
        generation, so the old-generation chunks are no longer served and can be
        reclaimed. Returns the count deleted.
        """
        stmt = delete(RAGChunk).where(
            RAGChunk.space_id == space_id,
            RAGChunk.embedding_model == embedding_model,
        )
        result = await self.db.execute(stmt)
        count = getattr(result, "rowcount", 0) or 0
        logger.debug(
            "rag_chunks_deleted_by_space_and_model",
            space_id=str(space_id),
            embedding_model=embedding_model,
            count=count,
        )
        return int(count)

    async def count_by_space_and_model(self, space_id: UUID, embedding_model: str) -> int:
        """Count a space's chunks that belong to one embedding generation."""
        stmt = select(func.count(RAGChunk.id)).where(
            RAGChunk.space_id == space_id,
            RAGChunk.embedding_model == embedding_model,
        )
        result = await self.db.execute(stmt)
        return int(result.scalar_one())

    async def count_for_space(self, space_id: UUID) -> int:
        """Count total chunks in a space."""
        stmt = select(func.count(RAGChunk.id)).where(RAGChunk.space_id == space_id)
        result = await self.db.execute(stmt)
        return result.scalar_one()

    async def bulk_create_chunks(self, chunks: list[RAGChunk]) -> int:
        """Bulk insert chunks, each with the words the lexical road reads.

        The one door a passage enters the table through: its words are written
        here, from its content, so no new passage is ever stored pending
        (ADR-242 amendment 2026-12-21). Tokenizing is CPU work, run in a thread
        once for the whole lot (measured 43 ms for 500 passages of 1,000
        characters on the workstation, 2026-12-21).

        Args:
            chunks: The passages to store, their words not set.

        Returns:
            The number of passages inserted.
        """
        if not chunks:
            return 0

        literals = await asyncio.to_thread(lexeme_literals, [chunk.content for chunk in chunks])
        for chunk, literal in zip(chunks, literals, strict=True):
            chunk.lexemes = literal
        self.db.add_all(chunks)
        await self.db.flush()

        logger.debug(
            "rag_chunks_bulk_created",
            count=len(chunks),
        )
        return len(chunks)
