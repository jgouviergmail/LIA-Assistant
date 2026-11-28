"""System indexing releases SQL before providers and publishes only its captured identity."""

from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import UsageLimitExceededError
from src.domains.rag_spaces import system_indexer
from src.domains.rag_spaces.generations import EmbeddingGeneration, configured_generation
from src.domains.rag_spaces.models import RAGChunk
from src.domains.rag_spaces.system_indexer import SystemSpaceIndexer
from src.infrastructure.llm.gemini_embeddings import GeminiRetrievalEmbeddings
from tests.helpers.embedding_transport import EmbeddingTransport, embedding_client
from tests.integration.domains.rag_spaces.test_embedding_spend_bounds import budgets as budgets
from tests.integration.domains.rag_spaces.test_system_index_single_writer import (
    _corpus_state,
)
from tests.integration.domains.rag_spaces.test_system_index_single_writer import (
    knowledge_dir as knowledge_dir,
)
from tests.integration.domains.rag_spaces.test_system_index_single_writer import (
    stale_system_space as stale_system_space,
)

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("probe", ["transaction", "generation", "budget"])
async def test_system_provider_boundary(
    async_engine: AsyncEngine,
    stale_system_space: UUID,
    knowledge_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    budgets: None,
    probe: str,
) -> None:
    target = configured_generation()
    monkeypatch.setattr(
        SystemSpaceIndexer, "_resolve_knowledge_dir", staticmethod(lambda: knowledge_dir)
    )
    if probe == "budget":
        monkeypatch.setattr(settings, "instance_daily_budget_eur", Decimal(0))

    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        pid = await db.scalar(text("SELECT pg_backend_pid()"))
        assert isinstance(pid, int)

        async def provider(texts: list[str]) -> None:
            if probe == "transaction":
                async with AsyncSession(async_engine) as observer:
                    held = await observer.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity WHERE pid = :pid "
                            "AND xact_start IS NOT NULL AND state = 'idle in transaction'"
                        ),
                        {"pid": pid},
                    )
                assert held == 0, "a provider wait retained the indexing transaction"
                assert not db.in_transaction()
            if probe == "generation":
                monkeypatch.setattr(settings, "rag_spaces_embedding_model", "later-model")
                monkeypatch.setattr(settings, "rag_spaces_embedding_dimensions", 8)

        transport = EmbeddingTransport(before_response=provider)

        def client(generation: EmbeddingGeneration) -> GeminiRetrievalEmbeddings:
            return embedding_client(transport, generation.model, generation.dimensions)

        monkeypatch.setattr(system_indexer, "get_rag_embeddings", client)
        if probe == "budget":
            with pytest.raises(UsageLimitExceededError):
                await SystemSpaceIndexer(db).index_faq_space()
            assert not transport.requests
            assert not db.in_transaction()
            assert await _corpus_state(async_engine, stale_system_space) == (0, 0, 0)
            return
        result = await SystemSpaceIndexer(db).index_faq_space()
    assert result["status"] == "success"
    async with AsyncSession(async_engine) as db:
        identities = list(
            (
                await db.execute(
                    select(RAGChunk.embedding_model, func.vector_dims(RAGChunk.embedding))
                    .where(RAGChunk.space_id == stale_system_space)
                    .distinct()
                )
            ).tuples()
        )
    assert identities == [(target.model, target.dimensions)]
