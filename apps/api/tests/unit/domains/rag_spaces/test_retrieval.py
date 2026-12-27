"""
Unit tests for RAG Spaces retrieval service.

Tests the retrieve_rag_context function with mocked repositories,
embeddings, the lexical road, and Redis. Also tests RAGContext dataclass
methods (to_prompt_context, truncate_to_token_budget).

Phase: evolution — RAG Spaces (User Knowledge Documents)
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
import structlog

from src.core.config import settings
from src.core.token_budget import count_external_tokens
from src.domains.rag_spaces.coverage import CorpusSizes
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.lexical import LexicalScope, LexicalScores
from src.domains.rag_spaces.mail_provenance import MailProvenance
from src.domains.rag_spaces.retrieval import dimension_is_ambiguous, retrieve_rag_context
from src.domains.rag_spaces.retrieved_context import RAGContext, RAGRetrievedChunk
from tests.unit.domains.rag_spaces.retrieval_harness import sql_session


@pytest.mark.unit
def test_a_dimension_is_ambiguous_only_when_one_model_holds_two() -> None:
    """The dimension predicate reads every vector of the scope: only when needed."""
    one = EmbeddingGeneration(model="m", dimensions=768)
    other = EmbeddingGeneration(model="m", dimensions=1536)
    elsewhere = EmbeddingGeneration(model="n", dimensions=768)
    assert dimension_is_ambiguous((one, other), other) is True
    assert dimension_is_ambiguous((other, elsewhere), other) is False
    assert dimension_is_ambiguous((other,), other) is False


# ============================================================================
# RAGRetrievedChunk / RAGContext dataclass tests
# ============================================================================


class TestRAGRetrievedChunk:
    """Tests for the RAGRetrievedChunk dataclass."""

    @pytest.mark.unit
    def test_fields_stored_correctly(self) -> None:
        """All fields are stored and accessible."""
        chunk = RAGRetrievedChunk(
            content="Some text about AI.",
            score=0.85,
            space_name="Research",
            original_filename="paper.pdf",
            chunk_index=3,
        )

        assert chunk.content == "Some text about AI."
        assert chunk.score == 0.85
        assert chunk.space_name == "Research"
        assert chunk.original_filename == "paper.pdf"
        assert chunk.chunk_index == 3


class TestRAGContext:
    """Tests for RAGContext dataclass methods."""

    @pytest.fixture
    def sample_chunks(self) -> list[RAGRetrievedChunk]:
        """Create a list of sample retrieved chunks."""
        return [
            RAGRetrievedChunk(
                content="Machine learning is a subset of AI.",
                score=0.92,
                space_name="Research",
                original_filename="ml_intro.pdf",
                chunk_index=0,
            ),
            RAGRetrievedChunk(
                content="Deep learning uses neural networks.",
                score=0.87,
                space_name="Research",
                original_filename="dl_guide.pdf",
                chunk_index=1,
            ),
            RAGRetrievedChunk(
                content="Natural language processing handles text.",
                score=0.75,
                space_name="NLP Notes",
                original_filename="nlp.txt",
                chunk_index=0,
            ),
        ]

    # --- to_prompt_context ---

    @pytest.mark.unit
    def test_to_prompt_context_empty(self) -> None:
        """Empty context returns empty string."""
        ctx = RAGContext(chunks=[], spaces_searched=0, total_results=0)

        assert ctx.to_prompt_context() == ""

    @pytest.mark.unit
    def test_to_prompt_context_contains_header(self, sample_chunks) -> None:
        """Prompt context starts with the RAG header section."""
        ctx = RAGContext(chunks=sample_chunks, spaces_searched=2, total_results=3)

        result = ctx.to_prompt_context()

        assert "## USER KNOWLEDGE SPACES (RAG Documents)" in result

    @pytest.mark.unit
    def test_to_prompt_context_carries_labels_not_instructions(self, sample_chunks) -> None:
        """The ONE instruction about documents travels with the response prompt's
        <UserDocuments> section (prompt audit 2026-09-12): a second copy in the
        content header is how « always cite » and « always synthesize » reached the
        model together. The header names the content; it does not instruct."""
        ctx = RAGContext(chunks=sample_chunks, spaces_searched=2, total_results=3)

        result = ctx.to_prompt_context()

        assert "cite the source document" not in result
        assert "personal document spaces" not in result
        assert "[Space: " in result and "Source: " in result

    @pytest.mark.unit
    def test_the_label_carries_the_message_line_when_known(self) -> None:
        """A mail passage says which message it is: measured 48/48 against 1/48 (2026-12-18)."""
        at = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
        signed, unsigned, plain = (
            RAGRetrievedChunk(
                content=content,
                score=0.9,
                space_name="Mail",
                original_filename="Quarterly plan.md",
                chunk_index=index,
                provenance=provenance,
            )
            for index, (content, provenance) in enumerate(
                [
                    ("The budget moves to March.", MailProvenance(sent_at=at, sender="Ana")),
                    ("No sender named here.", MailProvenance(sent_at=at, sender=None)),
                    ("An uploaded file.", None),
                ]
            )
        )

        lines = RAGContext(chunks=[signed, unsigned, plain]).to_prompt_context().splitlines()

        assert lines[lines.index("Source: Quarterly plan.md") + 1] == (
            "Message sent 2026-03-01T08:00+00:00 by Ana"
        )
        assert "Message sent 2026-03-01T08:00+00:00" in lines
        assert sum(line.startswith("Message sent") for line in lines) == 2

    @pytest.mark.unit
    def test_the_budget_counts_the_message_line(self) -> None:
        """A passage that fits without its message line does not fit with it."""
        passage = RAGRetrievedChunk(
            content="The budget moves to March.",
            score=0.9,
            space_name="Mail",
            original_filename="Quarterly plan.md",
            chunk_index=0,
        )
        labelled = replace(
            passage,
            provenance=MailProvenance(sent_at=datetime(2026, 3, 1, 8, 0, tzinfo=UTC), sender="Ana"),
        )
        budget = count_external_tokens(RAGContext(chunks=[passage]).to_prompt_context())

        assert RAGContext(chunks=[passage]).truncate_to_token_budget(budget).chunks == [passage]
        assert RAGContext(chunks=[labelled]).truncate_to_token_budget(budget).chunks == []

    @pytest.mark.unit
    def test_to_prompt_context_has_no_unfilled_placeholder(self, sample_chunks) -> None:
        import re

        ctx = RAGContext(chunks=sample_chunks, spaces_searched=2, total_results=3)
        assert not re.findall(r"(?<!\{)\{[a-zA-Z_]+\}(?!\})", ctx.to_prompt_context())

    @pytest.mark.unit
    def test_to_prompt_context_contains_chunk_metadata(self, sample_chunks) -> None:
        """Each chunk includes space name and source filename."""
        ctx = RAGContext(chunks=sample_chunks, spaces_searched=2, total_results=3)

        result = ctx.to_prompt_context()

        assert "[Space: Research]" in result
        assert "[Space: NLP Notes]" in result
        assert "Source: ml_intro.pdf" in result
        assert "Source: dl_guide.pdf" in result
        assert "Source: nlp.txt" in result

    @pytest.mark.unit
    def test_to_prompt_context_contains_chunk_content(self, sample_chunks) -> None:
        """Chunk text content appears in the prompt output."""
        ctx = RAGContext(chunks=sample_chunks, spaces_searched=2, total_results=3)

        result = ctx.to_prompt_context()

        assert "Machine learning is a subset of AI." in result
        assert "Deep learning uses neural networks." in result
        assert "Natural language processing handles text." in result

    @pytest.mark.unit
    def test_to_prompt_context_chunks_separated(self, sample_chunks) -> None:
        """Chunks are separated by --- dividers."""
        ctx = RAGContext(chunks=sample_chunks, spaces_searched=2, total_results=3)

        result = ctx.to_prompt_context()

        assert result.count("---") == len(sample_chunks)

    # --- truncate_to_token_budget ---

    @pytest.mark.unit
    def test_truncate_empty_context(self) -> None:
        """Truncating empty context returns self."""
        ctx = RAGContext(chunks=[], spaces_searched=0, total_results=0)

        result = ctx.truncate_to_token_budget(100)

        assert result.chunks == []

    @pytest.mark.unit
    def test_truncate_keeps_chunks_within_budget(self, sample_chunks) -> None:
        """Large budget keeps all chunks."""
        ctx = RAGContext(chunks=sample_chunks, spaces_searched=2, total_results=3)

        result = ctx.truncate_to_token_budget(10000)

        assert len(result.chunks) == 3

    @pytest.mark.unit
    def test_truncate_removes_chunks_exceeding_budget(self) -> None:
        """Very small budget truncates to fewer chunks."""
        chunks = [
            RAGRetrievedChunk(
                content="A " * 200,  # ~200 tokens
                score=0.9,
                space_name="S",
                original_filename="a.txt",
                chunk_index=0,
            ),
            RAGRetrievedChunk(
                content="B " * 200,
                score=0.8,
                space_name="S",
                original_filename="b.txt",
                chunk_index=1,
            ),
        ]
        ctx = RAGContext(chunks=chunks, spaces_searched=1, total_results=2)

        # Budget of 100 tokens should not fit both chunks (each ~200 tokens + 50 overhead)
        result = ctx.truncate_to_token_budget(100)

        assert len(result.chunks) < 2

    @pytest.mark.unit
    def test_truncate_preserves_metadata(self, sample_chunks) -> None:
        """Truncated context preserves spaces_searched and total_results."""
        ctx = RAGContext(chunks=sample_chunks, spaces_searched=5, total_results=42)

        result = ctx.truncate_to_token_budget(10000)

        assert result.spaces_searched == 5
        assert result.total_results == 42

    @pytest.mark.unit
    def test_truncate_zero_budget_returns_no_chunks(self, sample_chunks) -> None:
        """A budget of zero tokens returns no chunks."""
        ctx = RAGContext(chunks=sample_chunks, spaces_searched=2, total_results=3)

        result = ctx.truncate_to_token_budget(0)

        assert len(result.chunks) == 0


# ============================================================================
# retrieve_rag_context — async function
# ============================================================================


class TestRetrieveRagContext:
    """Tests for the retrieve_rag_context async function."""

    @pytest.fixture
    def user_id(self):
        return uuid4()

    @pytest.fixture
    def mock_db(self):
        return sql_session()

    @pytest.fixture(autouse=True)
    def owned_sql_sessions(self, mock_db: AsyncMock, monkeypatch: pytest.MonkeyPatch) -> None:
        """Stub the owned SQL boundary; actual transactions are proved on PostgreSQL."""

        @asynccontextmanager
        async def scope() -> AsyncIterator[AsyncMock]:
            yield mock_db

        monkeypatch.setattr("src.domains.rag_spaces.retrieval.get_db_context", scope)

    @pytest.fixture(autouse=True)
    def lexical_road(self, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
        """The road's counts are proved on PostgreSQL (``test_lexical_search.py``)."""
        road = AsyncMock(return_value=LexicalScores(bonuses={}, best=()))
        monkeypatch.setattr("src.domains.rag_spaces.retrieval.score_lexical", road)
        return road

    @pytest.fixture(autouse=True)
    def coverage_sizes(self, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
        """The sizes a coverage counts from are read on PostgreSQL (``test_search_coverage.py``)."""
        sizes = AsyncMock(return_value=CorpusSizes())
        monkeypatch.setattr("src.domains.rag_spaces.retrieval.snapshot_sizes", sizes)
        return sizes

    @pytest.fixture(autouse=True)
    def stored_generations(self, monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
        """Only the repository boundary is replaced; the reader groups actual identities."""

        async def stored(identities: list[UUID]) -> dict[UUID, list[EmbeddingGeneration]]:
            return {
                identity: [
                    EmbeddingGeneration(model=settings.rag_spaces_embedding_model, dimensions=10)
                ]
                for identity in identities
            }

        lookup = AsyncMock(side_effect=stored)
        repository = AsyncMock(stored_generations=lookup)
        monkeypatch.setattr(
            "src.domains.rag_spaces.retrieval.RAGGenerationRepository", lambda db: repository
        )
        return lookup

    @pytest.fixture
    def mock_settings(self):
        """Patch settings with sensible defaults for retrieval."""
        with patch("src.domains.rag_spaces.retrieval.settings") as mock_s:
            mock_s.rag_spaces_retrieval_limit = 5
            mock_s.rag_spaces_retrieval_min_score = 0.3
            mock_s.rag_spaces_max_context_tokens = 2000
            mock_s.rag_spaces_bm25_bonus_weight = 0.05
            mock_s.rag_spaces_embedding_model = settings.rag_spaces_embedding_model
            yield mock_s

    def _patch_metrics(self):
        """Context manager bundle for all Prometheus metric patches."""
        return (
            patch("src.domains.rag_spaces.retrieval.rag_retrieval_requests_total"),
            patch("src.domains.rag_spaces.retrieval.rag_retrieval_duration_seconds"),
            patch("src.domains.rag_spaces.retrieval.rag_retrieval_chunks_returned"),
            patch("src.domains.rag_spaces.retrieval.rag_retrieval_skipped_total"),
        )

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_no_active_spaces_returns_none(self, user_id, mock_db, mock_settings) -> None:
        """When user has no active spaces, returns None."""
        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = []

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository",
                return_value=mock_space_repo,
            ),
            patch("src.domains.rag_spaces.retrieval.RAGChunkRepository"),
            m1,
            m2,
            m3,
            m4,
        ):
            result = await retrieve_rag_context(
                user_id=user_id,
                query="What is AI?",
            )

        assert result is None

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_reindex_in_progress_still_serves_pinned_generation(
        self, user_id, mock_db, mock_settings, stored_generations
    ) -> None:
        """AC-001: a reindex no longer blocks reads — the pinned generation is served.

        The old global read-block (return None while REINDEX_FLAG_KEY is set) is
        gone. A space pinned to the OLD generation routes retrieval through it:
        the query is embedded with the pinned model AND the chunk search is
        filtered to it, so the stable generation stays fully searchable.
        """
        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = uuid4()
        space.name = "Research"
        space.serving_embedding_model = "text-embedding-old"
        stored_generations.side_effect = None
        stored_generations.return_value = {
            space.id: [EmbeddingGeneration(model="text-embedding-old", dimensions=10)]
        }

        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]

        mock_chunk_repo = AsyncMock()
        mock_chunk_repo.search_by_similarity.return_value = []

        captured: dict = {}

        async def _fake_embed(query, model=None, dimensions=None):
            captured["embed_model"] = model
            return [0.1] * 10

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository",
                return_value=mock_space_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.RAGChunkRepository",
                return_value=mock_chunk_repo,
            ),
            patch("src.domains.rag_spaces.retrieval.embed_rag_query_cached", _fake_embed),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch("src.domains.rag_spaces.retrieval.restore_embedding_context"),
            m1,
            m2,
            m3,
            m4,
        ):
            result = await retrieve_rag_context(
                user_id=user_id,
                query="What is AI?",
            )

        # NOT blocked (the core AC-001 change) and routed through the pinned generation.
        assert result is not None
        assert captured.get("embed_model") == "text-embedding-old"
        _, kwargs = mock_chunk_repo.search_by_similarity.call_args
        assert kwargs["embedding_model"] == "text-embedding-old"

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_no_semantic_results_returns_empty_context(
        self, user_id, mock_db, mock_settings
    ) -> None:
        """When semantic search returns nothing, returns RAGContext with empty chunks."""
        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = uuid4()
        space.name = "Notes"

        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]

        mock_chunk_repo = AsyncMock()
        mock_chunk_repo.search_by_similarity.return_value = []

        mock_embeddings = AsyncMock()
        mock_embeddings.aembed_query.return_value = [0.1] * 10

        mock_redis = AsyncMock()
        mock_redis.get.return_value = None  # No reindex flag

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository",
                return_value=mock_space_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.RAGChunkRepository",
                return_value=mock_chunk_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
                mock_embeddings.aembed_query,
            ),
            patch(
                "src.infrastructure.cache.redis.get_redis_cache",
                new_callable=AsyncMock,
                return_value=mock_redis,
            ),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch("src.domains.rag_spaces.retrieval.restore_embedding_context"),
            m1,
            m2,
            m3,
            m4,
        ):
            result = await retrieve_rag_context(
                user_id=user_id,
                query="Quantum physics",
            )

        assert result is not None
        assert result.chunks == []
        assert result.spaces_searched == 1

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_successful_hybrid_search(
        self, user_id, mock_db, mock_settings, lexical_road
    ) -> None:
        """Happy path: semantic search plus the lexical bonus returns scored chunks."""
        space_id = uuid4()
        chunk_id_1 = uuid4()
        chunk_id_2 = uuid4()

        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = space_id
        space.name = "Research"

        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]

        # Build mock chunks
        chunk_1 = MagicMock()
        chunk_1.id = chunk_id_1
        chunk_1.content = "AI is transforming industries."
        chunk_1.space_id = space_id
        chunk_1.chunk_index = 0
        chunk_1.document_id = uuid4()
        chunk_1.metadata_ = {
            "original_filename": "ai_report.pdf",
            "content_type": "application/pdf",
        }

        chunk_2 = MagicMock()
        chunk_2.id = chunk_id_2
        chunk_2.content = "Machine learning enables predictions."
        chunk_2.space_id = space_id
        chunk_2.chunk_index = 1
        chunk_2.document_id = uuid4()
        chunk_2.metadata_ = {
            "original_filename": "ml_book.pdf",
            "content_type": "application/pdf",
        }

        mock_chunk_repo = AsyncMock()
        # search_by_similarity returns (chunk, similarity_score) tuples
        mock_chunk_repo.search_by_similarity.return_value = [
            (chunk_1, 0.92),
            (chunk_2, 0.85),
        ]
        # The lexical road's bonuses, relative to the best of the scope.
        lexical_road.return_value = LexicalScores(
            bonuses={chunk_id_1: 1.0, chunk_id_2: 0.75}, best=(chunk_id_1,)
        )

        mock_embeddings = AsyncMock()
        mock_embeddings.aembed_query.return_value = [0.1] * 10

        mock_redis = AsyncMock()
        mock_redis.get.return_value = None

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository",
                return_value=mock_space_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.RAGChunkRepository",
                return_value=mock_chunk_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
                mock_embeddings.aembed_query,
            ),
            patch(
                "src.infrastructure.cache.redis.get_redis_cache",
                new_callable=AsyncMock,
                return_value=mock_redis,
            ),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch("src.domains.rag_spaces.retrieval.restore_embedding_context"),
            m1,
            m2,
            m3,
            m4,
        ):
            result = await retrieve_rag_context(
                user_id=user_id,
                query="Tell me about AI",
            )

        assert result is not None
        assert result.spaces_searched == 1
        assert [chunk.original_filename for chunk in result.chunks] == [
            "ai_report.pdf",
            "ml_book.pdf",
        ]
        assert result.chunks[0].space_name == "Research"
        # cos + weight × bonus: 0.92 + 0.05 × 1.0 and 0.85 + 0.05 × 0.75.
        assert [chunk.score for chunk in result.chunks] == pytest.approx([0.97, 0.8875])
        _, kwargs = lexical_road.call_args
        assert kwargs == {"keep": 1}

    @pytest.mark.asyncio
    @pytest.mark.unit
    @pytest.mark.parametrize("ambiguous", [False, True])
    async def test_the_lexical_scope_is_the_owner_spaces_and_generation(
        self, user_id, mock_db, mock_settings, stored_generations, lexical_road, ambiguous
    ) -> None:
        """Scores are read where the semantic search read: same owner, spaces, generation."""
        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = uuid4()
        space.name = "Research"
        model = settings.rag_spaces_embedding_model
        dimensions = [10, 20] if ambiguous else [10]
        stored_generations.side_effect = None
        stored_generations.return_value = {
            space.id: [EmbeddingGeneration(model=model, dimensions=size) for size in dimensions]
        }
        chunk = MagicMock(id=uuid4(), content="A fact.", space_id=space.id, chunk_index=0)
        chunk.document_id = uuid4()
        chunk.metadata_ = {"original_filename": "facts.txt"}
        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]
        mock_chunk_repo = AsyncMock()
        mock_chunk_repo.search_by_similarity.return_value = [(chunk, 0.9)]

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository", return_value=mock_space_repo
            ),
            patch(
                "src.domains.rag_spaces.retrieval.RAGChunkRepository", return_value=mock_chunk_repo
            ),
            patch(
                "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
                AsyncMock(return_value=[0.1] * 10),
            ),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch("src.domains.rag_spaces.retrieval.restore_embedding_context"),
            m1,
            m2,
            m3,
            m4,
        ):
            await retrieve_rag_context(user_id=user_id, query="What fact?")

        expected = [
            LexicalScope(
                user_id=user_id,
                space_ids=(space.id,),
                model=model,
                dimensions=size if ambiguous else None,
            )
            for size in dimensions
        ]
        assert [call.args[1] for call in lexical_road.await_args_list] == expected
        assert all(call.args[0] is mock_db for call in lexical_road.await_args_list)
        assert all(list(call.args[3]) == [chunk.id] for call in lexical_road.await_args_list)

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_the_retrieval_log_counts_mail_candidates_and_labels(
        self, user_id, mock_db, mock_settings
    ) -> None:
        """The proof of the deployment in production: counts, nothing of the mail."""
        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = uuid4()
        space.name = "Mail"
        thread, upload = uuid4(), uuid4()

        def passage(document: UUID, index: int, content: str) -> MagicMock:
            chunk = MagicMock(id=uuid4(), content=content, space_id=space.id, chunk_index=index)
            chunk.document_id = document
            chunk.metadata_ = {"original_filename": "Quarterly plan.md"}
            return chunk

        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]
        mock_chunk_repo = AsyncMock()
        mock_chunk_repo.search_by_similarity.return_value = [
            (passage(thread, 1, "Budget moves to March."), 0.9),
            (passage(thread, 2, "Delivery dates follow."), 0.85),
            (passage(upload, 0, "An uploaded note."), 0.8),
        ]
        mock_chunk_repo.mail_document_ids.return_value = {thread}
        mock_chunk_repo.header_passages.return_value = {
            thread: [(0, "# Quarterly plan\n\n## 2026-03-01T08:00+00:00 Ana\n\nHello.")]
        }

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository", return_value=mock_space_repo
            ),
            patch(
                "src.domains.rag_spaces.retrieval.RAGChunkRepository", return_value=mock_chunk_repo
            ),
            patch(
                "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
                AsyncMock(return_value=[0.1] * 10),
            ),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch("src.domains.rag_spaces.retrieval.restore_embedding_context"),
            m1,
            m2,
            m3,
            m4,
            structlog.testing.capture_logs() as logs,
        ):
            result = await retrieve_rag_context(user_id=user_id, query="When does it move?")

        (complete,) = [log for log in logs if log["event"] == "rag_retrieval_complete"]
        assert (complete["mail_candidates"], complete["mail_labelled"]) == (2, 2)
        assert result is not None
        ana = MailProvenance(sent_at=datetime(2026, 3, 1, 8, 0, tzinfo=UTC), sender="Ana")
        assert [chunk.provenance for chunk in result.chunks] == [ana, ana, None]
        assert set(mock_chunk_repo.mail_document_ids.call_args.args[0]) == {thread, upload}
        assert mock_chunk_repo.header_passages.call_args.args == (
            {thread},
            settings.rag_spaces_embedding_model,
        )

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_the_retrieval_log_carries_its_stage_durations(
        self, user_id, mock_db, mock_settings
    ) -> None:
        """Where a slow search spent its time, in whole milliseconds, nothing of the text."""
        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = uuid4()
        space.name = "Research"
        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]
        mock_chunk_repo = AsyncMock()
        mock_chunk_repo.search_by_similarity.return_value = []

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository", return_value=mock_space_repo
            ),
            patch(
                "src.domains.rag_spaces.retrieval.RAGChunkRepository", return_value=mock_chunk_repo
            ),
            patch(
                "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
                AsyncMock(return_value=[0.1] * 10),
            ),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch("src.domains.rag_spaces.retrieval.restore_embedding_context"),
            m1,
            m2,
            m3,
            m4,
            structlog.testing.capture_logs() as logs,
        ):
            await retrieve_rag_context(user_id=user_id, query="A private question")

        (complete,) = [log for log in logs if log["event"] == "rag_retrieval_complete"]
        durations = {key: complete[key] for key in ("embed_ms", "database_ms", "lexical_ms")}
        assert all(isinstance(value, int) and value >= 0 for value in durations.values())
        assert durations["lexical_ms"] <= durations["database_ms"]
        assert "A private question" not in str(complete)

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_embedding_context_always_restored(self, user_id, mock_db, mock_settings) -> None:
        """The caller embedding context is restored even if retrieval fails."""
        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = uuid4()
        space.name = "Test"

        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]

        mock_redis = AsyncMock()
        mock_redis.get.return_value = None

        mock_embeddings = AsyncMock()
        mock_embeddings.aembed_query.side_effect = RuntimeError("API down")

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository",
                return_value=mock_space_repo,
            ),
            patch("src.domains.rag_spaces.retrieval.RAGChunkRepository"),
            patch(
                "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
                mock_embeddings.aembed_query,
            ),
            patch(
                "src.infrastructure.cache.redis.get_redis_cache",
                new_callable=AsyncMock,
                return_value=mock_redis,
            ),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch(
                "src.domains.rag_spaces.retrieval.restore_embedding_context",
            ) as mock_clear,
            m1,
            m2,
            m3,
            m4,
        ):
            with pytest.raises(RuntimeError, match="API down"):
                await retrieve_rag_context(
                    user_id=user_id,
                    query="test",
                )

            mock_clear.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_chunks_below_min_score_filtered_out(
        self, user_id, mock_db, mock_settings
    ) -> None:
        """Chunks with hybrid scores below min_score are excluded."""
        space_id = uuid4()

        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = space_id
        space.name = "S"

        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]

        # Create a chunk with very low semantic score
        chunk = MagicMock()
        chunk.id = uuid4()
        chunk.content = "Irrelevant."
        chunk.space_id = space_id
        chunk.chunk_index = 0
        chunk.document_id = uuid4()
        chunk.metadata_ = {"original_filename": "junk.txt"}

        mock_chunk_repo = AsyncMock()
        # Very low similarity score
        mock_chunk_repo.search_by_similarity.return_value = [(chunk, 0.1)]

        mock_embeddings = AsyncMock()
        mock_embeddings.aembed_query.return_value = [0.1] * 10

        mock_redis = AsyncMock()
        mock_redis.get.return_value = None

        # Set a high min_score via settings
        mock_settings.rag_spaces_retrieval_min_score = 0.5

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository",
                return_value=mock_space_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.RAGChunkRepository",
                return_value=mock_chunk_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
                mock_embeddings.aembed_query,
            ),
            patch(
                "src.infrastructure.cache.redis.get_redis_cache",
                new_callable=AsyncMock,
                return_value=mock_redis,
            ),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch("src.domains.rag_spaces.retrieval.restore_embedding_context"),
            m1,
            m2,
            m3,
            m4,
        ):
            result = await retrieve_rag_context(
                user_id=user_id,
                query="test",
            )

        assert result is not None
        # Semantic 0.1 < min_score 0.5 → gated out before any BM25 bonus.
        assert len(result.chunks) == 0

    @pytest.mark.asyncio
    @pytest.mark.unit
    async def test_redis_unavailable_does_not_block_retrieval(
        self, user_id, mock_db, mock_settings
    ) -> None:
        """If Redis is unreachable, retrieval continues (reindex check skipped)."""
        space_id = uuid4()

        space = MagicMock(serving_embedding_model=None, embedding_rebuild=None)
        space.id = space_id
        space.name = "Fallback"

        mock_space_repo = AsyncMock()
        mock_space_repo.get_active_for_user.return_value = [space]

        chunk = MagicMock()
        chunk.id = uuid4()
        chunk.content = "Data despite Redis failure."
        chunk.space_id = space_id
        chunk.chunk_index = 0
        chunk.document_id = uuid4()
        chunk.metadata_ = {"original_filename": "data.txt"}

        mock_chunk_repo = AsyncMock()
        mock_chunk_repo.search_by_similarity.return_value = [(chunk, 0.95)]

        mock_embeddings = AsyncMock()
        mock_embeddings.aembed_query.return_value = [0.1] * 10

        m1, m2, m3, m4 = self._patch_metrics()
        with (
            patch(
                "src.domains.rag_spaces.retrieval.RAGSpaceRepository",
                return_value=mock_space_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.RAGChunkRepository",
                return_value=mock_chunk_repo,
            ),
            patch(
                "src.domains.rag_spaces.retrieval.embed_rag_query_cached",
                mock_embeddings.aembed_query,
            ),
            patch(
                "src.infrastructure.cache.redis.get_redis_cache",
                new_callable=AsyncMock,
                side_effect=ConnectionError("Redis down"),
            ),
            patch("src.domains.rag_spaces.retrieval.set_embedding_context"),
            patch("src.domains.rag_spaces.retrieval.restore_embedding_context"),
            m1,
            m2,
            m3,
            m4,
        ):
            result = await retrieve_rag_context(
                user_id=user_id,
                query="test",
            )

        assert result is not None
        assert len(result.chunks) == 1
        assert result.chunks[0].content == "Data despite Redis failure."
