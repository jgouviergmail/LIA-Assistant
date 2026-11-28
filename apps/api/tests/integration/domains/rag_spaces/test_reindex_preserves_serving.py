"""A rebuild never withdraws its last serving generation or an unrelated owner's pin."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import reindex
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace

pytestmark = pytest.mark.integration


async def _ready(db: AsyncSession, *, leased: bool) -> tuple[UUID, UUID, int]:
    """Persist a complete serving document; optionally retain its native source lease."""
    dimensions = settings.rag_spaces_embedding_dimensions
    space = RAGSpace(name="Synthetic rebuild continuity")
    db.add(space)
    await db.flush()
    document = RAGDocument(
        space_id=space.id,
        filename="continuity.txt",
        original_filename="continuity.txt",
        file_size=12,
        content_type="text/plain",
        status=RAGDocumentStatus.READY,
        embedding_model="serving-model",
        chunk_count=1,
        worker_id="serving-source-owner" if leased else None,
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=5) if leased else None,
    )
    db.add(document)
    await db.flush()
    db.add(
        RAGChunk(
            document_id=document.id,
            space_id=space.id,
            chunk_index=0,
            content="A complete last known good passage.",
            embedding=[1.0] + [0.0] * (dimensions - 1),
            embedding_model="serving-model",
        )
    )
    identities = space.id, document.id, dimensions
    await db.commit()
    return identities


@pytest.mark.parametrize("leased", [False, True])
async def test_dimension_change_keeps_the_last_good_passage(
    async_session: AsyncSession, leased: bool
) -> None:
    """A successful setup may record work, but may not destroy the currently served data."""
    _, document, dimensions = await _ready(async_session, leased=leased)
    target_dimensions = 768 if dimensions != 768 else 1024

    await reindex._persist_reindex_intent(async_session, [document], target_dimensions)

    passages = list(
        await async_session.scalars(
            select(RAGChunk.content).where(RAGChunk.document_id == document)
        )
    )
    assert passages == ["A complete last known good passage."]
    if leased:
        row = await async_session.get(RAGDocument, document, populate_existing=True)
        assert row is not None
        assert row.worker_id == "serving-source-owner"
        assert row.status == RAGDocumentStatus.READY


async def test_a_stale_flip_cannot_withdraw_a_different_serving_pin(
    async_session: AsyncSession,
) -> None:
    """An old coordinator cannot clear a later pin merely because documents match its target."""
    space_id, document_id, _ = await _ready(async_session, leased=False)
    space = await async_session.get(RAGSpace, space_id)
    document = await async_session.get(RAGDocument, document_id)
    assert space is not None and document is not None
    space.serving_embedding_model = "another-serving-generation"
    document.embedding_model = "serving-model"
    await async_session.commit()

    flipped = await reindex._flip_one_space_if_ready(
        async_session, space_id, "obsolete-generation", "serving-model"
    )

    assert not flipped
    await async_session.refresh(space)
    assert space.serving_embedding_model == "another-serving-generation"
