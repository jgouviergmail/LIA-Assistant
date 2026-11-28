"""
RAG Spaces router with FastAPI endpoints.

Provides CRUD operations for spaces and documents, plus admin
endpoints for reindexation after embedding model changes.

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from src.core.constants import RAG_SPACES_BULK_MAX
from src.core.content_disposition import attachment_disposition
from src.core.dependencies import get_db
from src.core.exceptions import BaseAPIException
from src.core.session_dependencies import (
    get_current_active_session,
    get_current_superuser_session,
)
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.rag_spaces.document_ops import (
    build_archive,
    bulk_delete_documents,
    download_document,
    move_documents,
)
from src.domains.rag_spaces.documents_router import router as documents_router
from src.domains.rag_spaces.drive_sync import RAGDriveSyncService, sync_folder_background
from src.domains.rag_spaces.mail_router import router as mail_router
from src.domains.rag_spaces.originals_router import router as originals_router
from src.domains.rag_spaces.processing import process_document
from src.domains.rag_spaces.reindex import get_reindex_status as _get_reindex_status
from src.domains.rag_spaces.reindex import start_reindexation
from src.domains.rag_spaces.schemas import (
    RAGDocumentBatchResponse,
    RAGDocumentIdsRequest,
    RAGDocumentMoveRequest,
    RAGDocumentResponse,
    RAGDocumentStatusResponse,
    RAGDrivePreflightResponse,
    RAGDriveSourceCreate,
    RAGDriveSourceResponse,
    RAGDriveSyncStatusResponse,
    RAGMailSourceResponse,
    RAGReindexResponse,
    RAGReindexStatusResponse,
    RAGSpaceCreate,
    RAGSpaceDetailResponse,
    RAGSpaceListQuery,
    RAGSpaceListResponse,
    RAGSpaceResponse,
    RAGSpaceToggleResponse,
    RAGSpaceUpdate,
    SystemSpaceListResponse,
    SystemSpaceReindexResponse,
    SystemSpaceResponse,
    SystemSpaceStalenessResponse,
)
from src.domains.rag_spaces.service import RAGSpaceService
from src.domains.rag_spaces.source_worker_lease import background_source_lease
from src.domains.rag_spaces.source_worker_runtime import run_source_worker
from src.domains.users.models import User
from src.infrastructure.async_utils import safe_fire_and_forget

router = APIRouter(
    prefix="/rag-spaces",
    tags=["RAG Spaces"],
    # Administrable capability: a switched-off feature refuses at the
    # door, not only in the planner catalogue.
    dependencies=capability_dependencies(PlatformCapability.RAG_SPACES),
)

# The cross-space documents listing (`/documents`) and the lost-originals admin
# doors (`/admin/originals`) are mounted FIRST: declared after `/{space_id}`
# the literals would be read as a space id.
router.include_router(documents_router)
router.include_router(originals_router)


# ============================================================================
# Admin: Reindexation (MUST be defined BEFORE /{space_id} routes to avoid
# FastAPI matching "admin" as a UUID path parameter)
# ============================================================================


@router.post(
    "/admin/reindex",
    response_model=RAGReindexResponse,
    summary="Trigger full reindexation (admin)",
)
async def trigger_reindex(
    user: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> RAGReindexResponse:
    """
    Trigger reindexation of all RAG documents across all users.

    Called after changing the embedding model in admin settings.
    Runs in background — poll the status endpoint for progress.
    """
    result = await start_reindexation(db)
    return RAGReindexResponse(**result)


@router.get(
    "/admin/reindex/status",
    response_model=RAGReindexStatusResponse,
    summary="Get reindexation status (admin)",
)
async def get_reindex_status(
    user: User = Depends(get_current_superuser_session),
) -> RAGReindexStatusResponse:
    """Check the status of an ongoing reindexation."""
    result = await _get_reindex_status()
    return RAGReindexStatusResponse(**result)


# ============================================================================
# Admin: System Spaces (MUST be defined BEFORE /{space_id} routes)
# ============================================================================


@router.get(
    "/admin/system-spaces",
    response_model=SystemSpaceListResponse,
    summary="List system knowledge spaces (admin)",
)
async def list_system_spaces(
    user: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> SystemSpaceListResponse:
    """List all system spaces with stats (document count, chunk count, staleness)."""
    service = RAGSpaceService(db)
    spaces = await service.get_system_spaces()
    return SystemSpaceListResponse(
        spaces=[SystemSpaceResponse(**s) for s in spaces],
        total=len(spaces),
    )


@router.post(
    "/admin/system-spaces/{space_name}/reindex",
    response_model=SystemSpaceReindexResponse,
    summary="Reindex a system space (admin)",
)
async def reindex_system_space(
    space_name: str,
    user: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> SystemSpaceReindexResponse:
    """Trigger reindexation of a system space (FAQ knowledge base).

    Raises:
        BaseAPIException: 409 when another worker holds the reindex claim, 500
            when the indexation itself failed.
    """
    from src.domains.rag_spaces.system_indexer import SystemSpaceIndexer

    indexer = SystemSpaceIndexer(db)
    result = await indexer.index_faq_space()

    if result["status"] == "error":
        raise BaseAPIException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=result.get("error", "Indexation failed"),
            log_event="system_space_reindex_failed",
            space_name=space_name,
        )

    # A declined claim is not "already up to date": the indexation did NOT run,
    # and answering 200 with chunks_created=0 would tell an admin the knowledge
    # base is current when it may be stale. The caller should simply retry once
    # the holder commits (ADR-162).
    if result.get("reason") == "claimed_by_another_worker":
        raise BaseAPIException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A reindexation of '{space_name}' is already in progress",
            log_event="system_space_reindex_claim_declined",
            space_name=space_name,
        )

    reindexed = result["status"] == "success"
    return SystemSpaceReindexResponse(
        message=(
            f"System space '{space_name}' reindexed successfully"
            if reindexed
            else f"System space '{space_name}' is already up to date"
        ),
        space_name=space_name,
        status="success" if reindexed else "skipped",
        chunks_created=result["chunks_created"],
        content_hash=result["content_hash"],
    )


@router.get(
    "/admin/system-spaces/{space_name}/staleness",
    response_model=SystemSpaceStalenessResponse,
    summary="Check system space staleness (admin)",
)
async def check_system_space_staleness(
    space_name: str,
    user: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> SystemSpaceStalenessResponse:
    """Check if a system space needs reindexation (content hash comparison)."""
    from src.domains.rag_spaces.system_indexer import SystemSpaceIndexer

    indexer = SystemSpaceIndexer(db)
    result = await indexer.check_staleness(space_name)
    return SystemSpaceStalenessResponse(
        space_name=space_name,
        **result,
    )


# ============================================================================
# Space CRUD
# ============================================================================


@router.get(
    "",
    response_model=RAGSpaceListResponse,
    summary="List user's RAG spaces",
)
async def list_spaces(
    criteria: Annotated[RAGSpaceListQuery, Query()],
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGSpaceListResponse:
    """List all RAG spaces for the current user with computed stats."""
    service = RAGSpaceService(db)
    spaces = await service.list_spaces(user.id, criteria)
    return RAGSpaceListResponse(
        spaces=spaces,
        total=len(spaces),
    )


@router.post(
    "",
    response_model=RAGSpaceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a RAG space",
)
async def create_space(
    data: RAGSpaceCreate,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGSpaceResponse:
    """Create a new RAG space for the current user."""
    service = RAGSpaceService(db)
    space = await service.create_space(
        user_id=user.id,
        name=data.name,
        description=data.description,
    )
    # Return with default stats (new space has no documents)
    return RAGSpaceResponse(
        **space.dict(),
        document_count=0,
        total_size=0,
        ready_document_count=0,
    )


@router.get(
    "/{space_id}",
    response_model=RAGSpaceDetailResponse,
    summary="Get space detail with documents",
)
async def get_space_detail(
    space_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGSpaceDetailResponse:
    """Get detailed view of a space including documents and Drive sources."""
    service = RAGSpaceService(db)
    detail = await service.get_space_detail(space_id, user.id)
    nested_keys = {"documents", "drive_sources", "mail_sources"}
    return RAGSpaceDetailResponse(
        **{k: v for k, v in detail.items() if k not in nested_keys},
        documents=[RAGDocumentResponse(**d) for d in detail["documents"]],
        drive_sources=[RAGDriveSourceResponse(**s) for s in detail.get("drive_sources", [])],
        mail_sources=[RAGMailSourceResponse(**s) for s in detail.get("mail_sources", [])],
    )


@router.patch(
    "/{space_id}",
    response_model=RAGSpaceResponse,
    summary="Update a RAG space",
)
async def update_space(
    space_id: UUID,
    data: RAGSpaceUpdate,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGSpaceResponse:
    """Update the owned space's metadata or favorite preference."""
    service = RAGSpaceService(db)
    result = await service.update_space_with_stats(
        space_id=space_id,
        user_id=user.id,
        name=data.name,
        description=data.description,
        is_favorite=data.is_favorite,
    )
    return RAGSpaceResponse(**result)


@router.delete(
    "/{space_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a RAG space",
)
async def delete_space(
    space_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a space with all its documents, chunks, and files."""
    service = RAGSpaceService(db)
    await service.delete_space(space_id, user.id)


@router.patch(
    "/{space_id}/toggle",
    response_model=RAGSpaceToggleResponse,
    summary="Toggle space activation",
)
async def toggle_space(
    space_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGSpaceToggleResponse:
    """Activate or deactivate a space for RAG retrieval."""
    service = RAGSpaceService(db)
    space = await service.toggle_space(space_id, user.id)
    return RAGSpaceToggleResponse(id=space.id, is_active=space.is_active)


# ============================================================================
# Document Management
# ============================================================================


@router.post(
    "/{space_id}/documents",
    response_model=RAGDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document",
)
async def upload_document(
    space_id: UUID,
    file: UploadFile,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGDocumentResponse:
    """
    Upload a document to a space.

    Accepted formats: TXT, MD, PDF, DOCX, PPTX, XLSX, CSV, RTF,
    HTML, ODT, ODS, ODP, EPUB, JSON, XML.
    The document is processed asynchronously (chunking + embedding).
    Poll the status endpoint to check processing progress.
    """
    service = RAGSpaceService(db)
    document = await service.upload_document(space_id, user.id, file)

    # Launch background processing
    safe_fire_and_forget(
        process_document(
            document_id=document.id,
            space_id=space_id,
            user_id=user.id,
            filename=document.filename,
            original_filename=document.original_filename,
            content_type=document.content_type,
        ),
        name=f"rag_process_{document.id}",
    )

    return RAGDocumentResponse.model_validate(document)


def _parse_ids(ids: str) -> list[UUID]:
    """The comma-separated ids of an archive link, validated and capped."""
    parts = [part for part in ids.split(",") if part]
    try:
        parsed = [UUID(part) for part in parts]
    except ValueError:
        raise BaseAPIException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "document_ids_invalid"},
            log_event="rag_archive_ids_invalid",
        ) from None
    if not parsed or len(parsed) > RAG_SPACES_BULK_MAX:
        raise BaseAPIException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "document_ids_invalid", "max": RAG_SPACES_BULK_MAX},
            log_event="rag_archive_ids_invalid",
        )
    return parsed


# Static segments before the ``{document_id}`` routes: ``archive``, ``move``
# and ``bulk-delete`` are not document ids.
@router.get(
    "/{space_id}/documents/archive",
    summary="Download several documents as one zip (ADR-259)",
)
async def download_documents_archive(
    space_id: UUID,
    ids: str = Query(..., description="Comma-separated document ids of the space"),
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """A zip named after the space, one member per document (original filenames)."""
    path, filename = await build_archive(RAGSpaceService(db), space_id, user.id, _parse_ids(ids))
    return FileResponse(
        path,
        media_type="application/zip",
        headers={"Content-Disposition": attachment_disposition(filename, "documents.zip")},
        background=BackgroundTask(os.remove, path),
    )


@router.post(
    "/{space_id}/documents/move",
    response_model=RAGDocumentBatchResponse,
    summary="Move documents to another space (ADR-259)",
)
async def move_space_documents(
    space_id: UUID,
    request: RAGDocumentMoveRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGDocumentBatchResponse:
    """Move uploaded documents (rows, chunks and files) into another space of yours."""
    return await move_documents(RAGSpaceService(db), space_id, user.id, request)


@router.post(
    "/{space_id}/documents/bulk-delete",
    response_model=RAGDocumentBatchResponse,
    summary="Delete several documents (ADR-259)",
)
async def bulk_delete_space_documents(
    space_id: UUID,
    request: RAGDocumentIdsRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGDocumentBatchResponse:
    """Delete the selected documents, reporting each id."""
    return await bulk_delete_documents(RAGSpaceService(db), space_id, user.id, request.ids)


@router.get(
    "/{space_id}/documents/{document_id}/download",
    summary="Download a document's file (ADR-259)",
)
async def download_space_document(
    space_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """The stored file, named after the original upload."""
    path, document = await download_document(RAGSpaceService(db), space_id, document_id, user.id)
    return FileResponse(
        path,
        media_type=document.content_type,
        headers={
            "Content-Disposition": attachment_disposition(document.original_filename, "document")
        },
    )


@router.delete(
    "/{space_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a document",
)
async def delete_document(
    space_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a document with its chunks and physical file."""
    service = RAGSpaceService(db)
    await service.delete_document(space_id, document_id, user.id)


@router.get(
    "/{space_id}/documents/{document_id}/status",
    response_model=RAGDocumentStatusResponse,
    summary="Get document processing status",
)
async def get_document_status(
    space_id: UUID,
    document_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGDocumentStatusResponse:
    """Check the processing status of an uploaded document."""
    service = RAGSpaceService(db)
    document = await service.get_document_status(space_id, document_id, user.id)
    return RAGDocumentStatusResponse(
        id=document.id,
        status=document.status,
        error_message=document.error_message,
        error_code=document.error_code,
        chunk_count=document.chunk_count,
    )


# ============================================================================
# Drive Sources
# ============================================================================


@router.get(
    "/{space_id}/drive-browse",
    response_model=dict,
    summary="Browse the contents of a folder of the connected drive",
)
async def browse_drive_contents(
    space_id: UUID,
    folder_id: str = Query(default="root"),
    page_token: str | None = Query(default=None),
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Browse Drive folder contents (folders + files) for the folder picker."""
    service = RAGDriveSyncService(db)
    return await service.browse_drive_contents(user.id, folder_id, page_token)


@router.post(
    "/{space_id}/drive-sources",
    response_model=RAGDriveSourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Link a Drive folder",
)
async def link_drive_folder(
    space_id: UUID,
    data: RAGDriveSourceCreate,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGDriveSourceResponse:
    """Link a folder of the connected drive to a RAG space for sync."""
    service = RAGDriveSyncService(db)
    source = await service.link_folder(space_id, user.id, data.folder_id, data.folder_name)
    return RAGDriveSourceResponse.model_validate(source)


@router.get(
    "/{space_id}/drive-sources",
    response_model=list[RAGDriveSourceResponse],
    summary="List linked Drive folders",
)
async def list_drive_sources(
    space_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> list[RAGDriveSourceResponse]:
    """List all the drive folders linked to a space."""
    service = RAGSpaceService(db)
    sources = await service.list_drive_sources(space_id, user.id)
    return [RAGDriveSourceResponse.model_validate(s) for s in sources]


@router.delete(
    "/{space_id}/drive-sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unlink a Drive folder",
)
async def unlink_drive_folder(
    space_id: UUID,
    source_id: UUID,
    delete_documents: bool = Query(default=False),
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Unlink a drive folder from a space."""
    service = RAGDriveSyncService(db)
    await service.unlink_folder(space_id, source_id, user.id, delete_documents)


@router.get(
    "/{space_id}/drive-sources/{source_id}/preflight",
    response_model=RAGDrivePreflightResponse,
    summary="Count what a Drive sync would index",
)
async def preflight_drive_sync(
    space_id: UUID,
    source_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGDrivePreflightResponse:
    """Walk the linked tree and count, exactly, what a sync would write (read-only)."""
    service = RAGDriveSyncService(db)
    report = await service.preflight(space_id, source_id, user.id)
    return RAGDrivePreflightResponse.model_validate(report)


@router.post(
    "/{space_id}/drive-sources/{source_id}/sync",
    response_model=RAGDriveSyncStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger Drive folder sync",
)
async def sync_drive_folder(
    space_id: UUID,
    source_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGDriveSyncStatusResponse:
    """Trigger manual sync of a Drive folder. Returns 202 Accepted."""
    service = RAGDriveSyncService(db)

    # Verify ownership, and that its drive is the one connected
    await service.require_live_source(space_id, source_id, user.id)

    # Atomic lock
    lease = background_source_lease("drive", source_id, space_id, user.id)
    acquired = await service.try_acquire_sync_lock(source_id, worker_id=lease.worker_id)
    if not acquired:
        raise BaseAPIException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sync already in progress",
            log_event="rag_drive_sync_already_running",
            source_id=str(source_id),
        )

    # Launch background sync
    safe_fire_and_forget(
        run_source_worker(lease, lambda: sync_folder_background(space_id, source_id, user.id)),
        name=f"drive_sync_{source_id}",
    )

    # Refetch after lock to return current status
    source = await service.get_sync_status(space_id, source_id, user.id)
    return RAGDriveSyncStatusResponse(
        sync_status=source.sync_status,
        last_sync_at=source.last_sync_at,
        file_count=source.file_count,
        synced_file_count=source.synced_file_count,
        error_message=source.error_message,
    )


@router.get(
    "/{space_id}/drive-sources/{source_id}/sync-status",
    response_model=RAGDriveSyncStatusResponse,
    summary="Get sync status",
)
async def get_drive_sync_status(
    space_id: UUID,
    source_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> RAGDriveSyncStatusResponse:
    """Get the current sync status of a Drive folder source."""
    service = RAGDriveSyncService(db)
    source = await service.get_sync_status(space_id, source_id, user.id)
    return RAGDriveSyncStatusResponse(
        sync_status=source.sync_status,
        last_sync_at=source.last_sync_at,
        file_count=source.file_count,
        synced_file_count=source.synced_file_count,
        error_message=source.error_message,
    )


# Mail sources (ADR-262) live in their own module — this file is frozen at its
# audited size — and inherit the prefix, the tags and the capability gate.
router.include_router(mail_router)
