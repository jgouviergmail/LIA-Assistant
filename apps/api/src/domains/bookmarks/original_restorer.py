"""Restore a kept answer's original while preserving its searchable projection.

A bookmark is immutable: rebuilding its local rendering requires no model,
embedding, or withdrawal of the document and passages already serving search.
The shared restoration door publishes complete bytes atomically (ADR-395).

Installed into ``rag_spaces.original_restoration`` at boot, which cannot import
this domain (``bookmarks`` imports ``rag_spaces``).
"""

from __future__ import annotations

from uuid import UUID

from src.core.i18n import normalize_language
from src.core.time_utils import resolve_user_timezone
from src.domains.bookmarks.indexing import render_bookmark
from src.domains.bookmarks.repository import BookmarkRepository
from src.domains.rag_spaces.drive_ingest import restore_in_place
from src.domains.rag_spaces.models import RAGDocumentSourceType
from src.domains.rag_spaces.repository import RAGDocumentRepository
from src.domains.users.repository import UserRepository
from src.infrastructure.database.session import get_db_context


async def restore_kept_answer_original(document_id: UUID) -> bool:
    """Restore the immutable answer without replacing its document or passages.

    Args:
        document_id: The projection whose stored file is gone.

    Returns:
        True when the original is available; False when the record or its
        owned projection no longer exists. Storage failures propagate to the
        restoration runner, which reports them without withdrawing the index.
    """
    async with get_db_context() as db:
        bookmark = await BookmarkRepository(db).get_by_projection(document_id)
        if bookmark is None:
            return False
        document = await RAGDocumentRepository(db).get_by_id(document_id)
        if (
            document is None
            or document.user_id != bookmark.user_id
            or document.source_type != RAGDocumentSourceType.BOOKMARK
        ):
            return False
        user = await UserRepository(db).get_by_id(bookmark.user_id)
        if user is None or not user.is_active or user.is_deleted:
            return False
        content = render_bookmark(
            bookmark,
            language=normalize_language(user.language),
            timezone=resolve_user_timezone(user).key,
        ).encode("utf-8")
        await restore_in_place(
            db, document, content, user_id=bookmark.user_id, space_id=document.space_id
        )
        return True
