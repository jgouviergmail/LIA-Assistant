"""Native package saves use cookie authentication and keep ZIP/CPU work outside SQL scopes."""

import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import ValidationError

from src.core.config import settings
from src.core.constants import WRITING_WORD_MAX_PACKAGE_BYTES
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.users.models import User
from src.domains.writing.errors import refuse
from src.domains.writing.native_editor import editor_document
from src.domains.writing.native_writer import commit_native_document, prepare_native_change
from src.domains.writing.schemas import DocumentView, SaveNativeDocument
from src.domains.writing.service import WritingService
from src.infrastructure.database.session import get_db_context

# Ordinary checkpoints use the same global HTTP flood backstop as JSON saves.
# They must not consume the separate creation/import allowance.
router = APIRouter()


@router.put("/{document_id}/native", response_model=DocumentView)
async def save_native_document(
    document_id: UUID,
    command: str = Form(description="Typed metadata and exact-head retry identity"),
    file: UploadFile = File(description="Edited native DOCX package"),
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Admit, then commit one exact native package; replay never publishes a second version."""
    if not settings.writing_docx_enabled:
        refuse("writing_word_unavailable", 403)
    try:
        payload = SaveNativeDocument.model_validate_json(command)
    except ValidationError:
        refuse("writing_invalid_file", 422)
    limit = min(settings.max_request_body_bytes, WRITING_WORD_MAX_PACKAGE_BYTES)
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        refuse("writing_file_too_large", 413)
    async with get_db_context() as db:
        service = WritingService(db)
        before = await service.read(user.id, document_id, payload.expected_revision)
        source = await service.native_source(user.id, before)
    content = await asyncio.to_thread(prepare_native_change, before, source, raw, payload)
    async with get_db_context() as db:
        result = await commit_native_document(db, user.id, document_id, payload, raw, content)
    result.native_editor = await asyncio.to_thread(
        editor_document,
        raw,
        result.word_blocks,
        revision=result.document.revision,
        identity=str(document_id),
        include_file=False,
    )
    return result
