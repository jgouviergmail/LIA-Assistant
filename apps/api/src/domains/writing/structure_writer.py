"""Publish native structure with the same owner fence, head and receipt as text edits."""

import base64
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.writing.errors import refuse
from src.domains.writing.schemas import Content, DocumentView, ImportedWord
from src.domains.writing.service import WritingService
from src.domains.writing.word_insertions import InsertWord


async def commit_native_edit(
    db: AsyncSession,
    owner: UUID,
    document: UUID,
    command: InsertWord,
    raw: bytes,
    *,
    imported: ImportedWord,
    image: bytes | None = None,
) -> DocumentView:
    """Commit one server-produced package; a stale actor or lost acknowledgement never inserts twice."""
    service = WritingService(db)
    row, digest, replay = await service.prepare(owner, document, command, fingerprint_bytes=image)
    if replay is not None:
        return replay
    service.require_head(row, command.expected_revision)
    if row.format != "docx" or not settings.writing_docx_enabled:
        refuse("writing_word_unavailable", 403)
    # The package was constructed and admitted before taking the owner fence.
    before = await service.read(owner, document, row.revision)
    content = Content(
        title=before.document.title,
        text=imported.text,
        word_blocks=imported.word_blocks,
        word_projection_version=imported.word_projection_version,
        word_source_revision=row.revision + 1,
        word_source_base64=base64.b64encode(raw).decode("ascii"),
        protected_phrases=before.protected_phrases,
        has_native_revisions=imported.has_native_revisions,
    )
    result = await service.append(row, content, "edit")
    service.record_receipt(owner, command.command_id, digest, result)
    return result
