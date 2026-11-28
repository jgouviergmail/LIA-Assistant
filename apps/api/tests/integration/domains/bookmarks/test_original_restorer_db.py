"""Restoring an immutable kept answer preserves its document and searchable passages."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import BOOKMARKS_SPACE_KIND
from src.domains.bookmarks import original_restorer
from src.domains.bookmarks.models import MessageBookmark
from src.domains.bookmarks.repository import BookmarkRepository
from src.domains.rag_spaces.generations import configured_generation
from src.domains.rag_spaces.models import (
    RAGChunk,
    RAGDocument,
    RAGDocumentSourceType,
    RAGDocumentStatus,
    RAGSpace,
)
from tests.fixtures.factories import UserFactory
from tests.helpers.committed_account_session import async_session as async_session

pytestmark = pytest.mark.integration


async def test_restoring_the_original_preserves_the_published_projection(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    @asynccontextmanager
    async def _session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(original_restorer, "get_db_context", _session)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    embeddings = MagicMock(
        side_effect=AssertionError("Restoring immutable bytes needs no provider")
    )
    monkeypatch.setattr("src.domains.rag_spaces.processing.get_rag_embeddings", embeddings)
    owner = UserFactory.create()
    async_session.add(owner)
    await async_session.flush()
    space = RAGSpace(
        name="Kept answers", user_id=owner.id, is_active=True, kind=BOOKMARKS_SPACE_KIND
    )
    async_session.add(space)
    await async_session.flush()
    projection = RAGDocument(
        space_id=space.id,
        user_id=owner.id,
        filename="erased.md",
        original_filename="Kept answer.md",
        file_size=12,
        content_type="text/markdown",
        status=RAGDocumentStatus.READY,
        source_type=RAGDocumentSourceType.BOOKMARK,
    )
    async_session.add(projection)
    await async_session.flush()
    generation = configured_generation()
    async_session.add(
        RAGChunk(
            document_id=projection.id,
            space_id=space.id,
            user_id=owner.id,
            chunk_index=0,
            content="The kept answer, as the search reads it.",
            embedding=[1.0, *([0.0] * (generation.dimensions - 1))],
            embedding_model=generation.model,
        )
    )
    bookmark = MessageBookmark(
        user_id=owner.id,
        content="The kept answer",
        request_content="The question",
        answered_at=datetime(2026, 11, 1, tzinfo=UTC),
        rag_document_id=projection.id,
        index_state="indexed",
    )
    async_session.add(bookmark)
    await async_session.commit()
    projection_id, bookmark_id = projection.id, bookmark.id

    result = await original_restorer.restore_kept_answer_original(projection_id)

    restored = await async_session.get(RAGDocument, projection_id, populate_existing=True)
    assert restored is not None, "Restoration withdrew the serving document"
    assert result is True
    embeddings.assert_not_called()
    path = tmp_path / str(restored.user_id) / str(restored.space_id) / restored.filename
    assert "The kept answer" in path.read_text(encoding="utf-8")
    remaining = await async_session.scalar(
        select(RAGChunk.id).where(RAGChunk.document_id == projection_id)
    )
    assert remaining is not None
    released = await async_session.scalar(
        select(MessageBookmark.rag_document_id).where(MessageBookmark.id == bookmark_id)
    )
    assert released == projection_id
    # Restoring immutable bytes must not schedule another paid projection.
    assert not await BookmarkRepository(async_session).claim_for_projection(
        bookmark_id, grace_seconds=60
    )
