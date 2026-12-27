"""Shared harness for RAG retrieval unit tests.

``retrieve_rag_context`` needs its collaborators patched to run: two
repositories, the query embedder, Redis, the lexical road, the
embedding-tracking context and four Prometheus metrics. Every test in
``test_retrieval*.py`` was rebuilding that stack by hand, which buried the one
line that actually differed between them.

This module builds the whole stack from a declarative corpus so a test reads as
"these chunks, these scores, this threshold — what comes back?". The lexical
road itself (counts in SQL) is proved on PostgreSQL in
``tests/integration/domains/rag_spaces/test_lexical_search.py``; here it is a
fake that gives each candidate its raw lexical score over the scope's best.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator, Collection, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

from src.domains.llm_config.jev_settings import JevSnapshot
from src.domains.rag_spaces.coverage import CorpusSizes, CoveredPassage, SpaceSize
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.jev_rerank import RerankPlan
from src.domains.rag_spaces.lexical import LexicalScope, LexicalScores

_RETRIEVAL = "src.domains.rag_spaces.retrieval"
_RERANK_OFFER = "src.domains.rag_spaces.rerank_offer"


@dataclass
class FakeChunk:
    """One indexed chunk with the two scores the fusion combines.

    Attributes:
        content: Chunk text.
        semantic: Cosine similarity the repository reports for this chunk.
        lexical: Raw lexical score of the chunk in its scope; its bonus is this
            score over the best of the scope.
        filename: Source document name carried through to the result.
        chunk_id: The passage.
        document_id: The document it was cut from; one of its own unless a test says.
    """

    content: str
    semantic: float
    lexical: float = 0.0
    filename: str = "doc.txt"
    chunk_id: UUID = field(default_factory=uuid4)
    document_id: UUID = field(default_factory=uuid4)


def sql_session() -> AsyncMock:
    """A session double whose savepoint is an async context manager, as SQLAlchemy's."""

    @contextlib.asynccontextmanager
    async def savepoint() -> AsyncIterator[None]:
        yield

    session = AsyncMock()
    session.begin_nested = MagicMock(side_effect=savepoint)
    return session


#: Both reranking usages off: what a search meets unless a test switches one on.
RERANK_OFF = RerankPlan(
    JevSnapshot(requested=False, readiness="ready"),
    JevSnapshot(requested=False, readiness="ready"),
)


def fake_lexical_road(
    chunks: list[FakeChunk],
    *,
    best_elsewhere: float = 0.0,
    best: tuple[UUID, ...] = (),
) -> AsyncMock:
    """A ``score_lexical`` double: a candidate's bonus is its raw score over the scope's best.

    Args:
        chunks: The candidates and their raw lexical scores.
        best_elsewhere: The raw score of the scope's best passage when it is not
            a candidate (the scope spans the whole space, candidates are its top).
        best: The scope's best passages the double reports (the lexical candidates).

    Returns:
        An ``AsyncMock`` with the real signature.
    """
    raw = {chunk.chunk_id: chunk.lexical for chunk in chunks}
    top = max([*raw.values(), best_elsewhere], default=0.0)

    async def score(
        db: object,
        scope: LexicalScope,
        query: str,
        candidate_ids: Collection[UUID],
        *,
        keep: int,
    ) -> LexicalScores:
        if top <= 0:
            return LexicalScores(bonuses={}, best=best[:keep])
        bonuses = {
            identity: raw[identity] / top
            for identity in candidate_ids
            if raw.get(identity, 0.0) > 0
        }
        return LexicalScores(bonuses=bonuses, best=best[:keep])

    return AsyncMock(side_effect=score)


def fake_sizes(
    space_id: UUID, *, parts: int, documents: int, passages: int, known: bool
) -> AsyncMock:
    """A ``snapshot_sizes`` double: every candidate's document holds ``parts`` passages.

    The real read (two statements over the documents' rows) is proved on PostgreSQL in
    ``tests/integration/domains/rag_spaces/test_search_coverage.py``.

    Args:
        space_id: The space every candidate belongs to.
        parts: The passages each candidate's document holds.
        documents: The ready documents the space holds.
        passages: The passages the space holds.
        known: False for a read that failed: nothing is counted.

    Returns:
        An ``AsyncMock`` with the real signature.
    """

    async def sizes(db: object, owner: UUID, candidates: Iterable[CoveredPassage]) -> CorpusSizes:
        found = {UUID(passage.document_id) for passage in candidates if passage.document_id}
        if not known:
            return CorpusSizes()
        return CorpusSizes(
            parts=dict.fromkeys(found, parts),
            space_of=dict.fromkeys(found, space_id),
            spaces={space_id: SpaceSize(documents=documents, passages=passages)},
        )

    return AsyncMock(side_effect=sizes)


@contextlib.contextmanager
def retrieval_stack(
    chunks: list[FakeChunk],
    *,
    space_id: UUID,
    space_name: str = "Docs",
    system: bool = False,
    lexical_best_elsewhere: float = 0.0,
    rerank: RerankPlan = RERANK_OFF,
    lexical_best: tuple[UUID, ...] = (),
    document_parts: int = 3,
    space_documents: int | None = None,
    space_passages: int | None = None,
    sizes_known: bool = True,
) -> Iterator[dict[str, Any]]:
    """Patch every collaborator of ``retrieve_rag_context`` for one corpus.

    Args:
        chunks: Chunks the semantic search returns, in the order it returns them.
        space_id: Space the chunks belong to.
        space_name: Display name carried into the results.
        system: Patch the system-space lookup instead of the user-space one.
        lexical_best_elsewhere: Raw lexical score of the scope's best passage
            outside the candidates.
        rerank: The reranking usages' snapshots the search reads (both off).
        lexical_best: The scope's best lexical passages the road reports.
        document_parts: The passages each chunk's document holds (the coverage's sizes).
        space_documents: The ready documents the space holds; one per chunk when omitted.
        space_passages: The passages the space holds; every document's when omitted.
        sizes_known: False for a search whose sizes could not be read.

    Yields:
        Dict of the doubles a test may want to assert on (``chunk_repo``,
        ``space_repo``, ``generation_repo``, ``lexical``, ``session``, ``sizes``,
        ``documents``: the read of the first documents' nearest passages, which returns
        none unless a test says — the read itself is proved on PostgreSQL in
        ``tests/integration/domains/rag_spaces/test_document_candidates_db.py``).
    """
    space = MagicMock(id=space_id, serving_embedding_model=None, embedding_rebuild=None)
    # ``MagicMock(name=...)`` names the double itself: the attribute is set apart.
    space.name = space_name

    generation_repo = AsyncMock()
    generation_repo.stored_generations.return_value = {
        space_id: [EmbeddingGeneration(model="stored-embedding-model", dimensions=8)]
    }
    space_repo = AsyncMock()
    if system:
        space_repo.get_active_system_spaces.return_value = [space]
    else:
        space_repo.get_active_for_user.return_value = [space]

    mock_chunks: list[MagicMock] = []
    for c in chunks:
        m = MagicMock()
        m.id = c.chunk_id
        m.content = c.content
        m.space_id = space_id
        m.chunk_index = len(mock_chunks)
        m.document_id = c.document_id
        m.metadata_ = {"original_filename": c.filename}
        mock_chunks.append(m)

    chunk_repo = AsyncMock()
    chunk_repo.search_by_similarity.return_value = [
        (m, c.semantic) for m, c in zip(mock_chunks, chunks, strict=True)
    ]
    chunk_repo.similarity_of.return_value = []
    documents = AsyncMock(return_value=[])
    lexical = fake_lexical_road(chunks, best_elsewhere=lexical_best_elsewhere, best=lexical_best)
    plan = AsyncMock(return_value=rerank)
    held = space_documents if space_documents is not None else len(chunks)
    sizes = fake_sizes(
        space_id,
        parts=document_parts,
        documents=held,
        passages=space_passages if space_passages is not None else held * document_parts,
        known=sizes_known,
    )

    redis = AsyncMock()
    redis.get.return_value = None

    session = sql_session()

    @contextlib.asynccontextmanager
    async def sql_scope() -> AsyncIterator[AsyncMock]:
        yield session

    with (
        patch(f"{_RETRIEVAL}.RAGSpaceRepository", return_value=space_repo),
        patch(f"{_RETRIEVAL}.get_db_context", sql_scope),
        patch(f"{_RETRIEVAL}.RAGGenerationRepository", return_value=generation_repo),
        patch(f"{_RETRIEVAL}.RAGChunkRepository", return_value=chunk_repo),
        patch(f"{_RETRIEVAL}.embed_rag_query_cached", AsyncMock(return_value=[0.1] * 8)),
        patch(
            "src.infrastructure.cache.redis.get_redis_cache",
            new_callable=AsyncMock,
            return_value=redis,
        ),
        patch(f"{_RETRIEVAL}.score_lexical", lexical),
        patch(f"{_RETRIEVAL}.snapshot_sizes", sizes),
        patch(f"{_RETRIEVAL}.nearest_in_documents", documents),
        patch(f"{_RERANK_OFFER}.rerank_plan", plan),
        patch(f"{_RETRIEVAL}.set_embedding_context"),
        patch(f"{_RETRIEVAL}.restore_embedding_context"),
        patch(f"{_RETRIEVAL}.rag_retrieval_requests_total"),
        patch(f"{_RETRIEVAL}.rag_system_retrieval_total"),
        patch(f"{_RETRIEVAL}.rag_retrieval_duration_seconds"),
        patch(f"{_RETRIEVAL}.rag_retrieval_chunks_returned"),
        patch(f"{_RETRIEVAL}.rag_retrieval_skipped_total"),
    ):
        yield {
            "space_repo": space_repo,
            "generation_repo": generation_repo,
            "chunk_repo": chunk_repo,
            "lexical": lexical,
            "session": session,
            "rerank_plan": plan,
            "documents": documents,
            "sizes": sizes,
        }


@contextlib.contextmanager
def retrieval_settings(
    *,
    min_score: float,
    bm25_bonus_weight: float = 0.05,
    limit: int = 5,
    max_context_tokens: int = 2000,
) -> Iterator[MagicMock]:
    """Patch the retrieval settings a test depends on, and only those."""
    with patch(f"{_RETRIEVAL}.settings") as s:
        s.rag_spaces_retrieval_limit = limit
        s.rag_spaces_retrieval_min_score = min_score
        s.rag_spaces_max_context_tokens = max_context_tokens
        s.rag_spaces_bm25_bonus_weight = bm25_bonus_weight
        s.rag_spaces_embedding_model = "current-embedding-model"
        yield s
