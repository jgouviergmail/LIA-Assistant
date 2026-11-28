"""Revision-checked lexical indices, loaded once without holding SQL across CPU work."""

import asyncio
from uuid import UUID

from rank_bm25 import BM25Okapi

from src.domains.rag_spaces.corpus_revision import read_corpus_revisions
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.repository import RAGChunkRepository
from src.infrastructure.database.session import get_db_context
from src.infrastructure.store.bm25_index import get_bm25_manager, tokenize_text
from src.infrastructure.utils.single_flight import run_single_flight


class CorpusChangedError(RuntimeError):
    """The requested SQL snapshot has changed before its lexical corpus could be loaded."""


def _signature(revisions: dict[UUID, int]) -> str:
    """Exact, stable scope and revision identity; no truncated content digest."""
    return ";".join(f"{identity}:{revision}" for identity, revision in sorted(revisions.items()))


async def _load_index(
    user_id: UUID | None,
    generation: EmbeddingGeneration,
    revisions: dict[UUID, int],
    cache_key: str,
    signature: str,
) -> tuple[BM25Okapi, list[str]] | None:
    manager = get_bm25_manager()
    cached = manager.get_cached_revision(cache_key, signature)
    if cached is not None:
        return cached
    space_ids = list(revisions)
    async with get_db_context() as db:
        await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        if await read_corpus_revisions(db, space_ids) != revisions:
            raise CorpusChangedError("RAG corpus changed before lexical snapshot loading")
        corpus = await RAGChunkRepository(db).get_corpus_for_spaces(
            user_id,
            space_ids,
            embedding_model=generation.model,
            embedding_dimensions=generation.dimensions,
        )
    if not corpus:
        return None
    # The owned SQL snapshot is closed before tokenization or index construction.
    return await asyncio.to_thread(
        manager.get_or_build_index,
        cache_key,
        [content for _, content in corpus],
        [str(identity) for identity, _ in corpus],
        corpus_revision=signature,
    )


def _score_candidates(
    index: tuple[BM25Okapi, list[str]], query: str, candidate_ids: set[UUID]
) -> dict[UUID, float]:
    """Normalize over the whole corpus, allocating bonuses only for semantic candidates."""
    bm25, identities = index
    scores = bm25.get_scores(tokenize_text(query))
    maximum = float(max(scores)) if len(scores) else 0.0
    if maximum <= 0:
        return {}
    candidates = {str(identity): identity for identity in candidate_ids}
    return {
        candidates[identity]: float(score) / maximum
        for identity, score in zip(identities, scores, strict=True)
        if identity in candidates
    }


async def score_lexical_snapshot(
    *,
    user_id: UUID | None,
    generation: EmbeddingGeneration,
    revisions: dict[UUID, int],
    query: str,
    candidate_ids: set[UUID],
) -> dict[UUID, float]:
    """Score a SQL-authorized snapshot; no caller may hold its session while awaiting.

    Cold readers of the same exact revision join one owned loader. A changed
    revision refuses that loader; the caller keeps its semantic snapshot without
    a lexical bonus, as for any other unavailable lexical enrichment.
    Cache entries stay in the existing bounded BM25 LRU, one per owner/generation.
    The space identities are part of the revision, preserving permission scope.
    """
    signature = _signature(revisions)
    scope = "system" if user_id is None else str(user_id)
    cache_key = f"{scope}:rag:{generation.model}:{generation.dimensions}"
    cached = get_bm25_manager().get_cached_revision(cache_key, signature)
    if cached is None:
        result = await run_single_flight(
            ("rag_lexical", cache_key, signature),
            lambda: _load_index(user_id, generation, revisions, cache_key, signature),
        )
        cached = result.value
    if cached is None:
        return {}
    return await asyncio.to_thread(_score_candidates, cached, query, candidate_ids)
