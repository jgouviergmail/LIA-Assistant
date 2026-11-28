"""Cookie-authenticated native insertions, with CPU work outside every database fence."""

import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile

from src.core.config import settings
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.users.models import User
from src.domains.writing.errors import refuse
from src.domains.writing.exports import render_file
from src.domains.writing.schemas import DocumentView, ImportedWord, WordBlock
from src.domains.writing.service import WritingService
from src.domains.writing.structure_writer import commit_native_edit
from src.domains.writing.word_files import import_word
from src.domains.writing.word_insertions import InsertWord, insert_word
from src.domains.writing.word_layout import read_word_presentation
from src.domains.writing.word_paragraphs import materialized_cursor
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

router = APIRouter(
    dependencies=(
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
)


def _prepare(
    raw: bytes, command: InsertWord, image: bytes | None, blocks: tuple[WordBlock, ...]
) -> tuple[bytes, ImportedWord, int]:
    """Build and admit the same native bytes before entering the write transaction."""
    block_id, offset = materialized_cursor(blocks, command.block_id, command.offset)
    mapped = command.model_copy(update={"block_id": block_id, "offset": offset})
    changed = insert_word(raw, mapped, image)
    focus = block_id + (2 if command.kind == "image" else 1)
    return changed, import_word(command.command_id, "document.docx", changed), focus


async def _insert(
    owner: UUID, document: UUID, command: InsertWord, image: bytes | None = None
) -> DocumentView:
    if not settings.writing_docx_enabled:
        refuse("writing_word_unavailable", 403)
    async with get_db_context() as db:
        service = WritingService(db)
        snapshot = await service.read(owner, document, command.expected_revision)
        if snapshot.document.format != "docx":
            refuse("writing_word_scope_conflict")
        source = await service.native_source(owner, snapshot)
    rendered = await render_file(snapshot, source)
    raw, imported, focus = await asyncio.to_thread(
        _prepare, rendered.content, command, image, snapshot.word_blocks
    )
    async with get_db_context() as db:
        result = await commit_native_edit(
            db, owner, document, command, raw, imported=imported, image=image
        )
        source = await WritingService(db).native_source(owner, result)
    if source is not None:
        presentation = await asyncio.to_thread(
            read_word_presentation,
            source,
            frozenset(block.id for block in result.word_blocks if not block.editable),
            tuple(block.text for block in result.word_blocks),
            projection_version=result.word_projection_version,
        )
        result.word_layout = presentation.paragraphs
        result.word_structure = presentation.structure
    result.word_insertion_focus = focus
    return result


@router.post("/{document_id}/table", response_model=DocumentView)
async def insert_table(
    document_id: UUID,
    command: InsertWord,
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Insert an editable native table at the person's acknowledged cursor."""
    if command.kind != "table":
        refuse("writing_word_scope_conflict")
    return await _insert(user.id, document_id, command)


@router.post("/{document_id}/image", response_model=DocumentView)
async def insert_image(
    document_id: UUID,
    command_id: UUID = Form(description="Retry identity"),
    expected_revision: int = Form(ge=1, description="Acknowledged head"),
    block_id: int = Form(ge=0, description="Admitted paragraph"),
    offset: int = Form(ge=0, description="UTF-16 cursor"),
    file: UploadFile = File(description="Raster to embed"),
    user: User = Depends(get_current_active_session_for_stream),
) -> DocumentView:
    """Read a bounded clipboard or uploaded raster without trusting its MIME declaration."""
    limit = settings.writing_max_image_bytes or settings.max_request_body_bytes
    image = await file.read(limit + 1)
    if len(image) > limit:
        refuse("writing_file_too_large", 413)
    return await _insert(
        user.id,
        document_id,
        InsertWord(
            command_id=command_id,
            expected_revision=expected_revision,
            block_id=block_id,
            offset=offset,
            kind="image",
        ),
        image,
    )
