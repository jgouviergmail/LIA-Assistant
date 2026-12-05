"""Native cookie-authenticated writing endpoints with private responses."""

import asyncio
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import Response

from src.core.config import settings
from src.core.dependencies import get_db
from src.core.private_http import private_response
from src.core.session_dependencies import (
    get_current_active_session,
    get_current_active_session_for_stream,
)
from src.core.stored_file_response import attachment_disposition
from src.domains.attachments.owned_copies import live_generated_file_source
from src.domains.attachments.service import raise_attachment_not_found
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.rag_spaces.document_access import (
    owned_document,
    owned_document_path,
    raise_document_file_missing,
    raise_document_not_found,
)
from src.domains.rag_spaces.service import RAGSpaceService
from src.domains.users.models import User
from src.domains.workbench.files_service import download_file
from src.domains.workbench.rate_limits import rate_limit_download
from src.domains.workbench.schemas.files import DownloadQuery
from src.domains.writing.assist_router import router as assist_router
from src.domains.writing.errors import refuse
from src.domains.writing.export_router import router as export_router
from src.domains.writing.exports import render_file
from src.domains.writing.figure_router import router as figure_router
from src.domains.writing.native_editor import editor_document
from src.domains.writing.native_router import router as native_router
from src.domains.writing.review_router import router as review_router
from src.domains.writing.schemas import (
    ArchiveDocument,
    CreateDocument,
    DocumentPage,
    DocumentView,
    DuplicateDocument,
    ImportDriveFile,
    ImportGeneratedDocument,
    ImportKnowledgeDocument,
    RestoreDocument,
    RevisionPage,
    SaveDocument,
)
from src.domains.writing.service import WritingService
from src.domains.writing.structure_router import router as structure_router
from src.domains.writing.text_files import file_name, import_text
from src.domains.writing.word_files import import_word, new_word
from src.domains.writing.word_layout import read_word_presentation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

router = APIRouter(prefix="/writing", tags=["Writing"], dependencies=[Depends(private_response)])
_source_dependencies = (
    [
        Depends(
            create_user_rate_limiter(
                "writing_source",
                max_calls=settings.writing_source_requests_per_minute,
                authenticate=get_current_active_session_for_stream,
            )
        )
    ]
    if settings.writing_source_requests_per_minute
    else []
)
router.include_router(assist_router)
router.include_router(figure_router)
router.include_router(export_router)
router.include_router(structure_router)
router.include_router(native_router)
router.include_router(review_router)


@router.get("", response_model=DocumentPage)
async def list_documents(
    archived: bool = Query(default=False, description="Show archived documents"),
    offset: int = Query(default=0, ge=0, description="Zero-based document offset"),
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db, scope="function"),
) -> DocumentPage:
    """List the person's private library."""
    return await WritingService(db).page(user.id, archived, offset)


@router.post("", response_model=DocumentView, dependencies=_source_dependencies)
async def create_document(
    payload: CreateDocument,
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Create a new document and first revision."""
    source = None
    if payload.format == "docx":
        if not settings.writing_docx_enabled:
            refuse("writing_word_unavailable", 403)
        payload, source = await asyncio.to_thread(new_word, payload)
    async with get_db_context() as db:
        return await WritingService(db).create(user.id, payload, original=source, origin="create")


@router.post("/import", response_model=DocumentView, dependencies=_source_dependencies)
async def import_document(
    command_id: UUID = Form(description="Retry identity for this upload"),
    file: UploadFile = File(description="Document to copy into the private workspace"),
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Validate the upload before taking a database session or a writer lock."""
    raw = await file.read(_import_byte_limit() + 1)
    return await _import_file(user.id, command_id, file.filename or "", raw)


@router.post("/from-generated", response_model=DocumentView, dependencies=_source_dependencies)
async def import_generated_document(
    command: ImportGeneratedDocument,
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Open a private copy of an existing document produced by LIA."""
    async with get_db_context() as db:
        source, path = await live_generated_file_source(db, user.id, command.attachment_id)
        filename = source.original_filename
    try:
        raw = await asyncio.to_thread(_read_import_file, path)
    except FileNotFoundError:
        raise_attachment_not_found(command.attachment_id)
    return await _import_file(user.id, command.command_id, filename, raw)


@router.post(
    "/from-knowledge-document",
    response_model=DocumentView,
    # A read of a space: its switch must be on too (ADR-280).
    dependencies=[*_source_dependencies, *capability_dependencies(PlatformCapability.RAG_SPACES)],
)
async def import_knowledge_document(
    command: ImportKnowledgeDocument,
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Open a private copy of a document of one of the person's spaces, active or not.

    The space's stored original is read, never its extracted text, under the import's own
    format and size rules (owner request 2026-12-03). 404 when the space or the document is
    not the person's; 404 ``document_file_missing`` when its original is gone (ADR-395).
    """
    async with get_db_context() as db:
        document = await owned_document(
            RAGSpaceService(db), command.space_id, command.document_id, user.id
        )
        stored, filename = document.filename, document.original_filename
    path = await asyncio.to_thread(owned_document_path, user.id, command.space_id, stored)
    if path is None:
        raise_document_not_found(command.document_id)
    try:
        raw = await asyncio.to_thread(_read_import_file, path)
    except FileNotFoundError:
        raise_document_file_missing(command.document_id)
    return await _import_file(user.id, command.command_id, filename, raw)


@router.post(
    "/from-drive",
    response_model=DocumentView,
    # The Tools' door to the drive: their switch must be on too (ADR-280).
    dependencies=[
        *_source_dependencies,
        Depends(rate_limit_download),
        *capability_dependencies(PlatformCapability.WORKBENCH),
    ],
)
async def import_drive_file(
    command: ImportDriveFile,
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Open a private copy of a file of the person's drive (owner request 2026-12-03).

    Read through the Tools' own download — one transfer at a time, the published ceiling,
    the drive's refusals in its words —, no session held while the drive answers (ADR-304).
    """
    got = await download_file(user.id, DownloadQuery(id=command.file_id))
    return await _import_file(user.id, command.command_id, got.filename, got.data)


def _import_byte_limit() -> int:
    """Use the shared upload envelope when the Writing-specific ceiling is disabled."""
    return settings.writing_max_import_bytes or settings.max_request_body_bytes


def _read_import_file(path: Path) -> bytes:
    """Read at most the workspace's byte envelope from the admitted source."""
    with path.open("rb") as file:
        return file.read(_import_byte_limit() + 1)


async def _import_file(owner: UUID, command: UUID, name: str, raw: bytes) -> DocumentView:
    """Use the same format, ownership and storage rules for the two import doors."""
    if len(raw) > _import_byte_limit():
        refuse("writing_file_too_large", 413)
    if name.lower().endswith(".docx"):
        if not settings.writing_docx_enabled:
            refuse("writing_word_unavailable", 403)
        payload: CreateDocument = await asyncio.to_thread(import_word, command, name, raw)
    else:
        payload = await asyncio.to_thread(import_text, command, name, raw)
    async with get_db_context() as db:
        return await WritingService(db).create(owner, payload, original=raw)


@router.get("/{document_id}", response_model=DocumentView)
async def read_document(
    document_id: UUID,
    revision: int | None = Query(default=None, ge=1, description="Specific historical revision"),
    user: User = Depends(get_current_active_session_for_stream),
    *,
    representation: Literal["preview", "native", "text"] = Query(
        default="preview",
        description=(
            "What the reader shows: the application's own page (preview), the native "
            "editor's package (native), or the saved words alone (text)"
        ),
    ),
) -> DocumentView:
    """Read a private document, or a revision of that same document.

    A reader of the words alone (the history's comparison) asks for ``text``: the Word
    package is then neither read back from its baseline revision nor laid out, which a
    comparison never shows.
    """
    async with get_db_context() as db:
        service = WritingService(db)
        snapshot = await service.read(user.id, document_id, revision)
        raw = (
            await service.native_source(user.id, snapshot)
            if snapshot.document.format == "docx" and representation != "text"
            else None
        )
    if raw is not None:
        if representation == "native":
            rendered = await render_file(snapshot, raw)
            snapshot.native_editor = await asyncio.to_thread(
                editor_document,
                rendered.content,
                snapshot.word_blocks,
                revision=snapshot.document.revision,
                identity=str(document_id),
            )
            return snapshot
        protected = frozenset(block.id for block in snapshot.word_blocks if not block.editable)
        texts = tuple(block.text for block in snapshot.word_blocks)
        presentation = await asyncio.to_thread(
            read_word_presentation,
            raw,
            protected,
            texts,
            projection_version=snapshot.word_projection_version,
        )
        snapshot.word_layout = presentation.paragraphs
        snapshot.word_structure = presentation.structure
    return snapshot


@router.get("/{document_id}/file", response_class=Response)
async def export_document(
    document_id: UUID,
    revision: int = Query(ge=1, description="Exact saved revision to download"),
    original: bool = Query(default=False, description="Download the uninterpreted import"),
    tracked: bool = Query(
        default=False,
        description="The accepted proposal as Word revisions (a review revision only)",
    ),
    user: User = Depends(get_current_active_session_for_stream),
) -> Response:
    """Download a private version or its separately retained import."""
    async with get_db_context() as db:
        service = WritingService(db)
        snapshot = await service.read(user.id, document_id, revision)
        imported = (
            await service.original(user.id, document_id)
            if original
            else await service.native_source(user.id, snapshot)
        )
        rendition = (
            await service.review_rendition(snapshot, imported) if tracked and not original else None
        )
    if tracked and rendition is None:
        refuse("writing_tracked_export_unavailable", 422)
    if original and imported is None:
        refuse("writing_original_not_found", 404)
    name = f"{file_name(snapshot.document.title) or document_id}.{snapshot.document.format}"
    if original:
        if not isinstance(imported, bytes):
            refuse("writing_original_not_found", 404)
        data = imported
    elif rendition is not None:
        data = await asyncio.to_thread(rendition.materialize)
    else:
        file = await render_file(snapshot, imported)
        data, name = file.content, file.name
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": attachment_disposition(name),
            "Cache-Control": "private, no-store",
            "Vary": "Cookie",
        },
    )


@router.put("/{document_id}", response_model=DocumentView)
async def save_document(
    document_id: UUID,
    payload: SaveDocument,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db, scope="function"),
) -> DocumentView:
    """Commit an edit conditional on the supplied base revision."""
    return await WritingService(db).save(user.id, document_id, payload)


@router.get("/{document_id}/history", response_model=RevisionPage)
async def read_history(
    document_id: UUID,
    offset: int = Query(default=0, ge=0, description="Zero-based history offset"),
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db, scope="function"),
) -> RevisionPage:
    """Read immutable, bounded edit history without fetching old prose."""
    return await WritingService(db).history(user.id, document_id, offset)


@router.post("/{document_id}/restore", response_model=DocumentView)
async def restore_document(
    document_id: UUID,
    payload: RestoreDocument,
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Restore an earlier revision in a new revision."""
    async with get_db_context() as db:
        service = WritingService(db)
        snapshot = await service.restore(user.id, document_id, payload)
        raw = (
            await service.native_source(user.id, snapshot)
            if snapshot.document.format == "docx"
            else None
        )
    if raw is not None:
        presentation = await asyncio.to_thread(
            read_word_presentation,
            raw,
            frozenset(block.id for block in snapshot.word_blocks if not block.editable),
            tuple(block.text for block in snapshot.word_blocks),
            projection_version=snapshot.word_projection_version,
        )
        snapshot.word_layout = presentation.paragraphs
        snapshot.word_structure = presentation.structure
    return snapshot


@router.post("/{document_id}/archive", response_model=DocumentView)
async def archive_document(
    document_id: UUID,
    payload: ArchiveDocument,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db, scope="function"),
) -> DocumentView:
    """Archive a document or move it back into the active library."""
    return await WritingService(db).archive(user.id, document_id, payload)


@router.post("/{document_id}/duplicate", response_model=DocumentView)
async def duplicate_document(
    document_id: UUID,
    payload: DuplicateDocument,
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Copy the requested private revision into a new document."""
    async with get_db_context() as db:
        return await WritingService(db).duplicate(user.id, document_id, payload)


@router.delete("/{document_id}", status_code=204)
async def erase_document(
    document_id: UUID,
    expected_revision: int = Query(ge=1, description="Confirmed head at deletion"),
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Erase a private document and all retained versions."""
    await WritingService(db).delete(user.id, document_id, expected_revision)
