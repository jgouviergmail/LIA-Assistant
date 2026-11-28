"""
Attachments API router.

Endpoints:
- POST /upload — Upload a file attachment (multipart)
- GET /{attachment_id} — Download/serve a file (ownership check)
- DELETE /{attachment_id} — Delete a file (ownership check)

Auth: Session-based (BFF pattern) via get_current_active_session.
Feature flag: ATTACHMENTS_ENABLED (routes registered conditionally).

Phase: evolution F4 — File Attachments & Vision Analysis
Created: 2026-03-09
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, UploadFile, status
from fastapi.responses import FileResponse, Response
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.content_disposition import SVG_MEDIA_TYPE
from src.core.conversation_selection import ConversationSelection
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.attachments.knowledge_copy import copy_knowledge_document
from src.domains.attachments.owned_copies import copy_bookmark, copy_generated
from src.domains.attachments.schemas import AttachmentUploadResponse
from src.domains.attachments.selection import upload_selection
from src.domains.attachments.service import AttachmentService
from src.domains.auth.dependencies import create_user_rate_limiter
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.users.conversation_authority import resolve_conversation_source
from src.domains.users.models import User

router = APIRouter(prefix="/attachments", tags=["Attachments"])

# The capability guards the UPLOAD alone (ADR-279). It used to sit on the
# router, so switching uploads off ALSO closed reading and deleting — including
# the files LIA produced, which the person can no longer create but can still
# legitimately keep, open and remove. A switch that removes an ability must not
# remove access to what that ability already produced.
_UPLOAD_GUARD = capability_dependencies(PlatformCapability.ATTACHMENTS)
_PREVIEW_RATE_LIMIT = create_user_rate_limiter("attachment_preview", max_calls=30)


@router.post(
    "/upload",
    response_model=AttachmentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a file attachment (image or document)",
    dependencies=_UPLOAD_GUARD,
)
async def upload_attachment(
    file: UploadFile,
    selection: ConversationSelection = Depends(upload_selection),
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> AttachmentUploadResponse:
    """
    Upload a file attachment for use in chat messages.

    Accepts the images and the document formats the instance allows — by
    default every format a knowledge space reads (``document_formats``).
    The type is decided by what the file IS, never by its declared type:
    an image and a signed document by their bytes, a text format by its
    name once its content is proven to be text.
    HEIC images are automatically converted to JPEG.
    A document's text is extracted for LLM analysis, under the attachments' cap.
    """
    service = AttachmentService(db)
    target = await resolve_conversation_source(db, user.id, selection)
    attachment = await service.upload(user_id=user.id, file=file, target=target)

    return AttachmentUploadResponse.model_validate(attachment)


class KnowledgeDocumentAttachmentRequest(ConversationSelection):
    """A document of one of the caller's knowledge spaces, to attach as a copy."""

    space_id: uuid.UUID = Field(description="The space the document belongs to (active or not).")
    document_id: uuid.UUID = Field(description="The document to copy into the attachments.")


@router.post(
    "/from-knowledge-document",
    response_model=AttachmentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Attach a copy of one of the caller's knowledge-space documents",
    # An upload AND a read of a space: both switches must be on (ADR-280).
    dependencies=[*_UPLOAD_GUARD, *capability_dependencies(PlatformCapability.RAG_SPACES)],
)
async def attach_knowledge_document(
    body: KnowledgeDocumentAttachmentRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> AttachmentUploadResponse:
    """Copy a `ready` document of the caller's space into their attachments.

    The document may belong to a paused space: attaching it copies its file
    and its text for THIS turn and activates nothing. 404 when the space or
    the document is not the caller's; 404 (`document_file_missing`) when its
    stored original is gone (ADR-395); 409 (`document_not_ready`) when the
    document's extraction is not proven.
    """
    target = await resolve_conversation_source(db, user.id, body)
    attachment = await copy_knowledge_document(
        db, user_id=user.id, space_id=body.space_id, document_id=body.document_id, target=target
    )
    return AttachmentUploadResponse.model_validate(attachment)


class BookmarkAttachmentRequest(ConversationSelection):
    """One of the caller's kept answers, to attach as a document."""

    bookmark_id: uuid.UUID = Field(description="The kept answer to attach.")


@router.post(
    "/from-bookmark",
    response_model=AttachmentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Attach a copy of one of the caller's kept answers",
    # An upload: reading one's own bookmarks is always open (ADR-282).
    dependencies=[*_UPLOAD_GUARD],
)
async def attach_bookmark(
    body: BookmarkAttachmentRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> AttachmentUploadResponse:
    """Attach the caller's kept answer as the Markdown its knowledge document reads.

    404 when the bookmark is not the caller's.
    """
    target = await resolve_conversation_source(db, user.id, body)
    attachment = await copy_bookmark(
        db, user_id=user.id, bookmark_id=body.bookmark_id, target=target
    )
    return AttachmentUploadResponse.model_validate(attachment)


class GeneratedFileAttachmentRequest(ConversationSelection):
    """One of the caller's generated files, to attach as a copy."""

    attachment_id: uuid.UUID = Field(description="The generated image or document to attach.")


@router.post(
    "/from-generated",
    response_model=AttachmentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Attach a copy of one of the caller's generated files",
    # An upload: the gallery itself stays open to read (ADR-279).
    dependencies=[*_UPLOAD_GUARD],
)
async def attach_generated_file(
    body: GeneratedFileAttachmentRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> AttachmentUploadResponse:
    """Copy a live generated file of the caller into their attachments.

    404 when the file is not the caller's live generated file (an upload, past
    its deadline, gone); 413/415 when an image passes the upload bounds.
    """
    target = await resolve_conversation_source(db, user.id, body)
    attachment = await copy_generated(
        db, user_id=user.id, attachment_id=body.attachment_id, target=target
    )
    return AttachmentUploadResponse.model_validate(attachment)


@router.get(
    "/{attachment_id}",
    summary="Download/serve an attachment file",
    responses={404: {"description": "Attachment not found or file missing from disk"}},
)
async def get_attachment(
    attachment_id: uuid.UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """
    Serve a file attachment with ownership verification.

    Returns the file with appropriate Content-Type header.
    Only the file owner can access their attachments.
    """
    from pathlib import Path

    settings = get_settings()
    service = AttachmentService(db)
    attachment = await service.get_for_user(
        attachment_id=attachment_id,
        user_id=user.id,
    )

    file_path = Path(settings.attachments_storage_path) / attachment.file_path

    # Defensive check: file may have been cleaned from disk but DB record persists
    if not file_path.is_file():
        from src.domains.attachments.service import raise_attachment_not_found

        raise_attachment_not_found(attachment_id)

    # "inline" lets the browser display the resource natively: images get the
    # long-press "Save Image" menu on mobile (iOS Safari, Android Chrome) and
    # PDFs open in the browser viewer — generated reports (ADR-226) and the
    # user's own uploaded PDFs alike (ownership is checked above either way).
    # Every other type keeps "attachment" to trigger a download prompt, an SVG
    # first of all: it is a page that runs scripts, and this is the API's origin.
    is_inline = (
        attachment.mime_type.startswith("image/") and attachment.mime_type != SVG_MEDIA_TYPE
    ) or attachment.mime_type == "application/pdf"

    return FileResponse(
        path=str(file_path),
        media_type=attachment.mime_type,
        filename=attachment.original_filename,
        content_disposition_type="inline" if is_inline else "attachment",
    )


@router.get("/{attachment_id}/preview", dependencies=[Depends(_PREVIEW_RATE_LIMIT)])
async def get_attachment_preview(
    attachment_id: uuid.UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Small source preview: owner/status/expiry checked before any file read."""
    from src.core.exceptions import BaseAPIException
    from src.domains.attachments.preview import PreviewUnavailable, build_preview
    from src.domains.attachments.service import raise_attachment_not_found

    attachment = await AttachmentService(db).get_for_user(
        attachment_id=attachment_id, user_id=user.id
    )
    if attachment.expires_at is not None and attachment.expires_at <= datetime.now(UTC):
        raise_attachment_not_found(attachment_id)
    try:
        preview = await build_preview(attachment, Path(get_settings().attachments_storage_path))
    except PreviewUnavailable as exc:
        raise BaseAPIException(
            status_code=422,
            detail="Preview unavailable",
            log_event="attachment_preview_unavailable",
            attachment_id=str(attachment_id),
        ) from exc
    return Response(
        content=preview.content,
        media_type=preview.media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Preview-Truncated": str(preview.truncated).lower(),
        },
    )


@router.delete(
    "/{attachment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an attachment",
)
async def delete_attachment(
    attachment_id: uuid.UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Delete a file attachment (DB record + file on disk).

    Only the file owner can delete their attachments.
    """
    service = AttachmentService(db)
    await service.delete_for_user_single(
        attachment_id=attachment_id,
        user_id=user.id,
    )
