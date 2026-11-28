"""
RAG Spaces service.

Business logic for space CRUD, document upload/delete, and lifecycle management.
Delegates to repositories for data access and processing.py for background tasks.

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import NoReturn

from fastapi import UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import RAG_SPACES_UPLOAD_READ_BYTES
from src.core.exceptions import BaseAPIException, raise_not_found_or_unauthorized
from src.domains.connectors.service import ConnectorService
from src.domains.rag_spaces import space_creation, space_deletion
from src.domains.rag_spaces.document_access import (
    originals_present,
    owned_document,
    require_deletable_document,
)
from src.domains.rag_spaces.document_deletion import delete_selected_document_rows
from src.domains.rag_spaces.drive_provider import active_drive_provider
from src.domains.rag_spaces.file_lifecycle import (
    FileWriteReceipt,
    capture_file,
    cleanup_retired_files,
    close_failed_file,
    observe_file,
    reserve_file,
    retire_document_file,
)
from src.domains.rag_spaces.file_repository import RAGFileRepository
from src.domains.rag_spaces.listing import SpaceListingRepository
from src.domains.rag_spaces.models import (
    RAGDocument,
    RAGDocumentStatus,
    RAGDriveSource,
    RAGMailSource,
    RAGSpace,
)
from src.domains.rag_spaces.repository import (
    RAGChunkRepository,
    RAGDocumentRepository,
    RAGDriveSourceRepository,
    RAGMailSourceRepository,
    RAGSpaceRepository,
)
from src.domains.rag_spaces.schemas import RAGSpaceListQuery, RAGSpaceResponse
from src.domains.rag_spaces.space_creation import SpaceCreationScope
from src.domains.rag_spaces.space_mutation import publish_activation, source_update_values
from src.domains.rag_spaces.upload_storage import prepare_space_directory, write_uploaded_file
from src.domains.users.file_writers import account_file_write
from src.domains.users.repository import UserRepository
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_rag_spaces import rag_documents_total_count

logger = get_logger(__name__)

# Extension-to-MIME mapping for defense-in-depth validation
_EXT_TO_MIME: dict[str, str] = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".rtf": "application/rtf",
    ".html": "text/html",
    ".htm": "text/html",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".epub": "application/epub+zip",
    ".json": "application/json",
    ".xml": "application/xml",
    # Pictures of pages, read by OCR (2026-11-26): a browser often declares HEIC as octet-stream.
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".bmp": "image/bmp",
}


# ============================================================================
# Exception Helpers
# ============================================================================


def raise_space_not_found(space_id: uuid.UUID) -> NoReturn:
    """Raise 404 when space is not found or not owned by user."""
    raise BaseAPIException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="RAG space not found",
        log_event="rag_space_not_found",
        space_id=str(space_id),
    )


def raise_space_limit_exceeded(max_spaces: int) -> NoReturn:
    """Raise 400 when user exceeds max spaces limit."""
    raise BaseAPIException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Maximum number of spaces reached ({max_spaces})",
        log_event="rag_space_limit_exceeded",
        max_spaces=max_spaces,
    )


def raise_document_limit_exceeded(max_docs: int) -> NoReturn:
    """Raise 400 when space exceeds max documents limit."""
    raise BaseAPIException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Maximum number of documents per space reached ({max_docs})",
        log_event="rag_document_limit_exceeded",
        max_docs=max_docs,
    )


def raise_file_too_large(file_size: int, max_size_mb: int) -> NoReturn:
    """Raise 413 when file exceeds size limit."""
    raise BaseAPIException(
        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        detail=f"File too large (max {max_size_mb}MB)",
        log_event="rag_file_too_large",
        file_size=file_size,
        max_size_mb=max_size_mb,
    )


def raise_file_type_not_allowed(content_type: str) -> NoReturn:
    """Raise 415 when file MIME type is not allowed."""
    raise BaseAPIException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail=f"File type not allowed: {content_type}",
        log_event="rag_file_type_not_allowed",
        content_type=content_type,
    )


def raise_system_space_protected(space_id: uuid.UUID, operation: str) -> NoReturn:
    """Raise 403 when attempting to modify a system space."""
    raise BaseAPIException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Cannot {operation} a system space",
        log_event="rag_system_space_protected",
        space_id=str(space_id),
        operation=operation,
    )


def raise_space_managed_by_domain(space_id: uuid.UUID, kind: str) -> NoReturn:
    """403: a space another domain manages by role cannot be deleted by hand."""
    raise BaseAPIException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"code": "space_managed_by_domain", "kind": kind},
        log_event="rag_space_managed_by_domain",
        space_id=str(space_id),
        kind=kind,
    )


def raise_system_space_not_found(space_name: str) -> NoReturn:
    """Raise 404 when system space is not found by name."""
    raise BaseAPIException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="System space not found",
        log_event="rag_system_space_not_found",
        space_name=space_name,
    )


# ============================================================================
# Service
# ============================================================================


async def _read_document_upload(file: UploadFile) -> tuple[str, str, str, bytes]:
    """Validate the declared type and bound bytes before allocating a disk destination."""
    # Resolve MIME type: use client header, fall back to extension mapping
    # (browsers often send application/octet-stream for .md, .csv, etc.)
    content_type = file.content_type or "application/octet-stream"
    original_filename = file.filename or "unnamed"
    ext = Path(original_filename).suffix.lower()
    expected_mime = _EXT_TO_MIME.get(ext)

    if content_type == "application/octet-stream" and expected_mime:
        content_type = expected_mime

    allowed_types = [t.strip() for t in settings.rag_spaces_allowed_types.split(",")]
    if content_type not in allowed_types:
        raise_file_type_not_allowed(content_type)

    # Validate file extension matches claimed MIME type (defense-in-depth)
    if expected_mime and expected_mime != content_type:
        raise_file_type_not_allowed(content_type)

    # Read file content with size limit (streaming to avoid unbounded RAM usage)
    max_size_bytes = settings.rag_spaces_max_file_size_mb * 1024 * 1024
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(RAG_SPACES_UPLOAD_READ_BYTES)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > max_size_bytes:
            raise_file_too_large(total_read, settings.rag_spaces_max_file_size_mb)
        chunks.append(chunk)
    content = b"".join(chunks)
    return original_filename, content_type, ext, content


class RAGSpaceService:
    """Service for RAG space and document management."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.space_repo = RAGSpaceRepository(db)
        self.doc_repo = RAGDocumentRepository(db)
        self.chunk_repo = RAGChunkRepository(db)
        self.source_repo = RAGDriveSourceRepository(db)
        self.mail_source_repo = RAGMailSourceRepository(db)

    # ========================================================================
    # Space CRUD
    # ========================================================================

    async def list_spaces(
        self, user_id: uuid.UUID, criteria: RAGSpaceListQuery | None = None
    ) -> list[RAGSpaceResponse]:
        """List every matching owned space and its statistics in one SQL snapshot."""
        return await SpaceListingRepository(self.db).list_metadata(
            user_id, criteria or RAGSpaceListQuery()
        )

    async def lock_creation_owner(self, user_id: uuid.UUID) -> None:
        """All source creators serialize the account quota with current active ownership."""
        if await UserRepository(self.db).get_by_id_for_preference_update(user_id) is None:
            raise_not_found_or_unauthorized("account", user_id)

    async def validate_creation(
        self, user_id: uuid.UUID, name: str, description: str | None = None
    ) -> SpaceCreationScope:
        request = space_creation.normalize_creation(name, description)
        count = await self.space_repo.count_for_user(user_id)
        if count >= settings.rag_spaces_max_spaces_per_user:
            raise_space_limit_exceeded(settings.rag_spaces_max_spaces_per_user)
        existing = await self.space_repo.get_by_name_for_user(user_id, request.name)
        if existing is not None:
            raise BaseAPIException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A space with this name already exists",
                log_event="rag_space_duplicate_name",
            )
        return SpaceCreationScope(request, count, settings.rag_spaces_max_spaces_per_user)

    async def create_space(
        self,
        user_id: uuid.UUID,
        name: str,
        description: str | None = None,
        *,
        commit: bool = True,
        space_id: uuid.UUID | None = None,
    ) -> RAGSpace:
        """Create a new RAG space with limit enforcement."""
        await self.lock_creation_owner(user_id)
        scope = await self.validate_creation(user_id, name, description)
        try:
            space = await space_creation.create_space_row(
                self.space_repo, user_id, scope.request, space_id=space_id
            )
            if not commit:
                return space
            await self.db.commit()
            space_creation.publish_space_creation()

            logger.info(
                "rag_space_created",
                space_id=str(space.id),
                user_id=str(user_id),
            )
            return space

        except IntegrityError:
            await self.db.rollback()
            raise BaseAPIException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A space named '{name}' already exists",
                log_event="rag_space_duplicate_name",
                name=name,
            ) from None

    async def get_space(
        self, space_id: uuid.UUID, user_id: uuid.UUID, *, for_update: bool = False
    ) -> RAGSpace:
        """Get a space with ownership verification."""
        space = (
            await self.space_repo.get_by_id_for_owner_update(space_id, user_id)
            if for_update
            else await self.space_repo.get_by_id(space_id)
        )
        if not space or space.user_id != user_id:
            raise_space_not_found(space_id)
        return space

    async def get_space_detail(self, space_id: uuid.UUID, user_id: uuid.UUID) -> dict:
        """Get space with documents, Drive sources, and computed stats."""
        space = await self.get_space(space_id, user_id)
        stats = await self.doc_repo.get_space_stats(space_id)
        documents = await self.doc_repo.get_all_for_space(space_id)
        drive_sources = await self.source_repo.get_all_for_space(space_id)
        mail_sources = await self.mail_source_repo.get_all_for_space(space_id)
        active_drive = await active_drive_provider(user_id, ConnectorService(self.db))
        # Whether each original is still stored (ADR-395), in one worker thread.
        presence = await originals_present(documents)
        return {
            **space.dict(),
            **stats,
            "documents": [
                {**doc.dict(), "original_available": presence[doc.id]} for doc in documents
            ],
            "drive_sources": [src.dict() for src in drive_sources],
            "mail_sources": [src.dict() for src in mail_sources],
            "active_drive": active_drive,
        }

    async def update_space(
        self,
        space_id: uuid.UUID,
        user_id: uuid.UUID,
        name: str | None = None,
        description: str | None = None,
        *,
        commit: bool = True,
        is_favorite: bool | None = None,
    ) -> RAGSpace:
        """Update a space (partial update)."""
        space = await self.get_space(space_id, user_id, for_update=True)
        if space.is_system:
            raise_system_space_protected(space_id, "update")

        update_data = source_update_values(name, description, is_favorite=is_favorite)

        if update_data:
            try:
                space = await self.space_repo.update(space, update_data)
                if commit:
                    await self.db.commit()
            except IntegrityError:
                await self.db.rollback()
                raise BaseAPIException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"A space named '{name}' already exists",
                    log_event="rag_space_duplicate_name",
                    name=name,
                ) from None

        if update_data:
            logger.info(
                "rag_space_updated",
                space_id=str(space_id),
                fields=list(update_data.keys()),
            )
        return space

    async def update_space_with_stats(
        self,
        space_id: uuid.UUID,
        user_id: uuid.UUID,
        name: str | None = None,
        description: str | None = None,
        *,
        is_favorite: bool | None = None,
    ) -> dict:
        """Update a space and return it with computed stats."""
        space = await self.update_space(
            space_id, user_id, name, description, is_favorite=is_favorite
        )
        stats = await self.doc_repo.get_space_stats(space_id)
        return {**space.dict(), **stats}

    async def delete_space(
        self, space_id: uuid.UUID, user_id: uuid.UUID, *, commit: bool = True
    ) -> uuid.UUID:
        """Delete a space with all its documents, chunks, and files.

        A space another domain manages by role (meetings, kept answers) is
        refused: its owner would re-create it at the next projection, so the
        deletion would be undone in silence (2026-09-16 design, amending
        ADR-258). Renaming and switching it off stay open.
        """
        space = await self.get_space(space_id, user_id, for_update=True)
        if space.is_system:
            raise_system_space_protected(space_id, "delete")
        if space.kind is not None:
            raise_space_managed_by_domain(space_id, space.kind)

        # Snapshot document statuses BEFORE cascade delete (for gauge updates)
        documents = await self.doc_repo.get_all_for_space(space_id)
        active, statuses = space.is_active, tuple(doc.status for doc in documents)
        retirement_id = await RAGFileRepository(self.db).retire_space(user_id, space_id)

        # DB operations in a single transaction: bulk-delete chunks, then cascade space → docs
        await self.chunk_repo.delete_by_space(space_id)
        await self.space_repo.delete(space)
        if not commit:
            return retirement_id
        await self.db.commit()

        # The journal resumes even when this caller loses the commit acknowledgement.
        if not await cleanup_retired_files(only_ids=(retirement_id,)):
            logger.warning("rag_space_file_cleanup_pending", space_id=str(space_id))
        space_deletion.publish_space_deletion(active, statuses)

        logger.info(
            "rag_space_deleted",
            space_id=str(space_id),
            user_id=str(user_id),
        )
        return retirement_id

    async def toggle_space(self, space_id: uuid.UUID, user_id: uuid.UUID) -> RAGSpace:
        """Toggle space activation."""
        space = await self.get_space(space_id, user_id, for_update=True)
        return await self.set_space_activation(space_id, user_id, not space.is_active)

    async def set_space_activation(
        self, space_id: uuid.UUID, user_id: uuid.UUID, active: bool, *, commit: bool = True
    ) -> RAGSpace:
        """Source desired activation, used by the GUI toggle and confirmed native changes."""
        space = await self.get_space(space_id, user_id, for_update=True)
        if space.is_system:
            raise_system_space_protected(space_id, "toggle")
        if space.is_active == active:
            return space
        space = await self.space_repo.update(space, {"is_active": active})
        if not commit:
            return space
        await self.db.commit()

        publish_activation(space.is_active)

        logger.info(
            "rag_space_toggled",
            space_id=str(space_id),
            is_active=space.is_active,
        )
        return space

    # ========================================================================
    # Document Management
    # ========================================================================

    async def upload_document(
        self,
        space_id: uuid.UUID,
        user_id: uuid.UUID,
        file: UploadFile,
        *,
        commit: bool = True,
        document_id: uuid.UUID | None = None,
        file_receipt: FileWriteReceipt | None = None,
    ) -> RAGDocument:
        """
        Upload a document to a space.

        Validates format/size, writes to disk, creates DB record with
        status=pending, and returns the document. The caller is
        responsible for launching the background processing task.
        With commit=False the caller must keep the receipt to reconcile its
        exact file on rollback; row and file publication still share its commit.
        """
        if not commit and file_receipt is None:
            raise ValueError("A deferred file publication requires its caller's receipt")
        async with account_file_write(self.db, user_id):
            space = await self.get_space(
                space_id, user_id, for_update=True
            )  # Own upload/quota fence
            if space.is_system:
                raise_system_space_protected(space_id, "upload")

            # Check document limit
            doc_count = await self.doc_repo.count_for_space(space_id)
            if doc_count >= settings.rag_spaces_max_docs_per_space:
                raise_document_limit_exceeded(settings.rag_spaces_max_docs_per_space)

            original_filename, content_type, ext, content = await _read_document_upload(file)
            file_size = len(content)

            # Generate UUID-based filename (anti-traversal)
            stored_filename = f"{uuid.uuid4().hex}{ext}"

            # Write to disk, in a directory resolved and created off the loop.
            storage_dir = await prepare_space_directory(
                settings.rag_spaces_storage_path, user_id, space_id
            )
            file_path = storage_dir / stored_filename
            ticket = await reserve_file(user_id, space_id, stored_filename)
            if file_receipt is not None:
                file_receipt.ticket = ticket
            try:
                await write_uploaded_file(file_path, content)
                _, digest = await capture_file(stored_filename, user_id, space_id)
                if digest is None:
                    raise FileNotFoundError("The completed upload is no longer present")
                await observe_file(ticket, digest)
                document = await self.doc_repo.create(
                    {
                        **({"id": document_id} if document_id is not None else {}),
                        "space_id": space_id,
                        "user_id": user_id,
                        "filename": stored_filename,
                        "original_filename": original_filename,
                        "file_size": file_size,
                        "content_type": content_type,
                        # Durable-job (audit F001): created PENDING; the fire-and-forget
                        # process_document claims it (PENDING -> PROCESSING + lease). A
                        # crash before/after the claim leaves a recoverable row.
                        "status": RAGDocumentStatus.PENDING,
                    }
                )
                await RAGFileRepository(self.db).publish(ticket)
                if not commit:
                    return document
                await self.db.commit()
            except (Exception, asyncio.CancelledError) as error:
                await finish_owned_task(
                    asyncio.create_task(
                        close_failed_file(
                            self.db, ticket, unwritten=isinstance(error, FileExistsError)
                        )
                    )
                )
                raise

            rag_documents_total_count.labels(status="processing").inc()

            logger.info(
                "rag_document_uploaded",
                document_id=str(document.id),
                space_id=str(space_id),
                content_type=content_type,
                file_size=file_size,
            )
            return document

    async def delete_document(
        self,
        space_id: uuid.UUID,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        commit: bool = True,
    ) -> uuid.UUID:
        """Delete a document with its chunks and physical file.

        A kept answer's projection is refused: the bookmark is the record, and
        its document goes with the bookmark (2026-09-16 design, part A).
        With ``commit=False``, only transactional rows are removed; the caller
        owns verification, commit acknowledgment, file cleanup and telemetry.
        """
        await self.get_space(space_id, user_id, for_update=True)
        document = await owned_document(self, space_id, document_id, user_id)
        await self.db.refresh(document, with_for_update=True)
        require_deletable_document(document)
        retirement = await retire_document_file(self.db, document)

        # DB operations in a single transaction: chunks + document record
        await self.chunk_repo.delete_by_document(document_id)
        await self.doc_repo.delete(document)
        if not commit:
            return retirement
        await self.db.commit()
        await cleanup_retired_files(only_ids=(retirement,))

        rag_documents_total_count.labels(status=document.status).dec()

        # Ids only: a display name is written by the person (or a third party).
        logger.info(
            "rag_document_deleted",
            document_id=str(document_id),
            space_id=str(space_id),
        )
        return retirement

    async def delete_selected_document_rows(
        self, space_id: uuid.UUID, document_ids: tuple[uuid.UUID, ...], user_id: uuid.UUID
    ) -> tuple[uuid.UUID, ...]:
        """Remove the exact batch in the caller's transaction, without commit or file effects."""
        return await delete_selected_document_rows(self.db, space_id, document_ids, user_id)

    async def get_document_status(
        self,
        space_id: uuid.UUID,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> RAGDocument:
        """Get document processing status with ownership verification."""
        return await owned_document(self, space_id, document_id, user_id)

    # ========================================================================
    # Drive Sources
    # ========================================================================

    async def list_drive_sources(
        self,
        space_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[RAGDriveSource]:
        """List all Drive folder sources linked to a space.

        Args:
            space_id: RAG space ID.
            user_id: Owning user ID.

        Returns:
            List of RAGDriveSource records.
        """
        await self.get_space(space_id, user_id)  # Verify ownership
        return await self.source_repo.get_all_for_space(space_id)

    async def list_mail_sources(
        self,
        space_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[RAGMailSource]:
        """Every Gmail label linked to a space (ADR-262), after the ownership check."""
        await self.get_space(space_id, user_id)
        return await self.mail_source_repo.get_all_for_space(space_id)

    async def get_drive_source(
        self,
        space_id: uuid.UUID,
        source_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> RAGDriveSource:
        """Get a single Drive source with ownership verification.

        Args:
            space_id: RAG space ID.
            source_id: Drive source ID.
            user_id: Owning user ID.

        Returns:
            RAGDriveSource instance.

        Raises:
            BaseAPIException: If space or source is not found.
        """
        await self.get_space(space_id, user_id)  # Verify ownership
        source = await self.source_repo.get_by_id_and_space(source_id, space_id)
        if not source:
            raise BaseAPIException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Drive source not found",
                log_event="rag_drive_source_not_found",
                source_id=str(source_id),
                space_id=str(space_id),
            )
        return source

    # ========================================================================
    # System Spaces (admin operations)
    # ========================================================================

    async def get_system_spaces(self) -> list[dict]:
        """List all system spaces with stats (document_count, chunk_count)."""
        spaces = await self.space_repo.get_system_spaces()
        result = []
        for space in spaces:
            stats = await self.doc_repo.get_space_stats(space.id)
            chunk_count = await self.chunk_repo.count_for_space(space.id)
            result.append({**space.dict(), **stats, "chunk_count": chunk_count})
        return result

    async def get_system_space_by_name(self, name: str) -> RAGSpace:
        """Get a system space by name, raising 404 if not found."""
        space = await self.space_repo.get_system_space_by_name(name)
        if not space:
            raise_system_space_not_found(name)
        return space

    async def create_system_space(
        self,
        name: str,
        description: str | None = None,
    ) -> RAGSpace:
        """Create a new system space (no user_id, is_system=True)."""
        try:
            space = await self.space_repo.create(
                {
                    "user_id": None,
                    "name": name.strip(),
                    "description": description.strip() if description else None,
                    "is_system": True,
                    "is_active": True,
                }
            )
            await self.db.commit()

            logger.info(
                "rag_system_space_created",
                space_id=str(space.id),
                name=name,
            )
            return space

        except IntegrityError:
            await self.db.rollback()
            raise BaseAPIException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A system space named '{name}' already exists",
                log_event="rag_system_space_duplicate_name",
                name=name,
            ) from None

    async def update_system_space_hash(
        self,
        space_id: uuid.UUID,
        content_hash: str,
    ) -> RAGSpace:
        """Update the content hash of a system space after indexation."""
        space = await self.space_repo.get_by_id(space_id)
        if not space or not space.is_system:
            raise_system_space_not_found(str(space_id))
        space = await self.space_repo.update(space, {"content_hash": content_hash})
        await self.db.commit()
        logger.info(
            "rag_system_space_hash_updated",
            space_id=str(space_id),
            content_hash=content_hash,
        )
        return space
