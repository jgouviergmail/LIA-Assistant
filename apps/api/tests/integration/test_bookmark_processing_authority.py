"""Real automatic indexing stops before spending and never publishes after account revocation."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces import processing
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus
from src.domains.usage_limits.models import UserUsageLimit
from src.domains.usage_limits.service import UsageLimitService
from src.domains.users.models import User
from src.infrastructure.llm.gemini_embeddings import GeminiRetrievalEmbeddings
from tests.helpers.committed_account_session import async_session as async_session
from tests.helpers.embedding_transport import EmbeddingTransport, embedding_client
from tests.integration.domains.bookmarks.test_bookmarks_db import _document, _space
from tests.integration.domains.rag_spaces.test_embedding_spend_bounds import budgets as budgets

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "scenario",
    [
        "valid",
        "inactive",
        "deleted",
        "keep_off",
        "rag_off",
        "revoked_during_batch",
        "taken_over",
        "quota",
    ],
)
async def test_bookmark_processing_checks_live_authority_before_spend_and_publication(
    async_session: AsyncSession,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    scenario: str,
    budgets: None,
) -> None:
    monkeypatch.setattr(settings, "bookmarks_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = test_user.id
    space = await _space(async_session, test_user)
    doc = await _document(async_session, test_user, space, RAGDocumentStatus.PENDING)
    identity, space_id, filename = doc.id, space.id, doc.filename
    path = tmp_path / str(owner) / str(space_id) / filename
    path.parent.mkdir(parents=True)
    path.write_text("A saved answer that must require an active account.", encoding="utf-8")
    await async_session.commit()
    if scenario == "inactive":
        test_user.is_active = False
    elif scenario == "deleted":
        test_user.deleted_at = datetime.now(UTC)
    elif scenario == "keep_off":
        monkeypatch.setattr(settings, "bookmarks_enabled", False)
    elif scenario == "rag_off":
        monkeypatch.setattr(settings, "rag_spaces_enabled", False)
    await async_session.commit()

    if scenario == "quota":
        async_session.add(UserUsageLimit(user_id=owner, is_usage_blocked=True))
        await async_session.commit()
        await UsageLimitService.invalidate_cache_static(owner)

    async def before_response(texts: list[str]) -> None:
        assert not async_session.in_transaction()
        if scenario == "revoked_during_batch":
            await async_session.execute(
                update(User).where(User.id == owner).values(is_active=False)
            )
            await async_session.commit()
        elif scenario == "taken_over":
            await async_session.execute(
                update(RAGDocument)
                .where(RAGDocument.id == identity)
                .values(worker_id="new-bookmark-worker")
            )
            await async_session.commit()

    transport = EmbeddingTransport(before_response=before_response)

    def embeddings(generation: EmbeddingGeneration) -> GeminiRetrievalEmbeddings:
        return embedding_client(transport, generation.model, generation.dimensions)

    monkeypatch.setattr(processing, "get_rag_embeddings", embeddings)
    ok = await processing.process_document(
        document_id=identity,
        space_id=space_id,
        user_id=owner,
        filename=filename,
        original_filename="saved.md",
        content_type="text/markdown",
    )
    assert ok == (scenario == "valid")
    assert len(transport.requests) == int(
        scenario in {"valid", "revoked_during_batch", "taken_over"}
    )
    count = await async_session.scalar(
        select(func.count(RAGChunk.id)).where(RAGChunk.document_id == identity)
    )
    assert bool(count) == (scenario == "valid")
    status = await async_session.scalar(
        select(RAGDocument.status).where(RAGDocument.id == identity)
    )
    expected_status = RAGDocumentStatus.READY if scenario == "valid" else RAGDocumentStatus.ERROR
    if scenario == "taken_over":
        expected_status = RAGDocumentStatus.PROCESSING
    elif scenario == "quota":
        expected_status = RAGDocumentStatus.PENDING
    assert status == expected_status
    assert path.exists()
