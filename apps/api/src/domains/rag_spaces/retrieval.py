"""
RAG Spaces retrieval service.

Performs hybrid search (semantic + BM25) across user's active spaces
or system spaces, and returns formatted context for prompt injection.

Supports two modes:
- User mode: searches user-owned spaces (default)
- System mode: searches system spaces (FAQ, app knowledge) via system_only=True

Standalone service importable from any LangGraph node.

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from functools import lru_cache
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import RAG_RETRIEVAL_SNAPSHOT_ATTEMPTS
from src.core.debug_observation import observe
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.token_budget import count_external_tokens
from src.domains.rag_spaces.corpus_revision import read_corpus_revisions
from src.domains.rag_spaces.embedding import embed_rag_query_cached
from src.domains.rag_spaces.generation_repository import RAGGenerationRepository
from src.domains.rag_spaces.generations import EmbeddingGeneration, rebuild_of
from src.domains.rag_spaces.lexical import CorpusChangedError, score_lexical_snapshot
from src.domains.rag_spaces.repository import RAGChunkRepository, RAGSpaceRepository
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.embedding_context import (
    get_embedding_context,
    restore_embedding_context,
    set_embedding_context,
)
from src.infrastructure.observability.metrics_rag_spaces import (
    rag_retrieval_chunks_returned,
    rag_retrieval_duration_seconds,
    rag_retrieval_requests_total,
    rag_retrieval_skipped_total,
    rag_system_retrieval_total,
)

logger = structlog.get_logger(__name__)


@dataclass
class RAGRetrievedChunk:
    """A single retrieved chunk with metadata."""

    content: str
    score: float
    space_name: str
    original_filename: str
    chunk_index: int
    #: The document it was cut from: what a whole read of that document names.
    document_id: str | None = None


@lru_cache(maxsize=1)
def _context_labels() -> dict[str, str]:
    """The retrieved-context labels, read once from the versioned prompt store."""
    return dict(parse_prompt_sections(read_prompt_file("rag_context_format"), 2))


@dataclass
class RAGContext:
    """Result of RAG retrieval across user's or system's active spaces."""

    chunks: list[RAGRetrievedChunk] = field(default_factory=list)
    spaces_searched: int = 0
    total_results: int = 0
    context_type: str = "user"  # "user" or "system"

    def to_prompt_context(self) -> str:
        """Format retrieved chunks as prompt context for injection.

        The block NAMES its content (a header and per-chunk labels, all read
        from ``rag_context_format.txt``); the instruction on how to use it is
        the response prompt's own, in the section that wraps this block.
        """
        if not self.chunks:
            return ""

        labels = _context_labels()
        header = labels["system_header" if self.context_type == "system" else "user_header"]
        lines = [header + "\n"]
        for chunk in self.chunks:
            lines.append(labels["chunk_space"].format(space_name=chunk.space_name))
            lines.append(labels["chunk_source"].format(original_filename=chunk.original_filename))
            lines.append(chunk.content)
            lines.append(labels["chunk_separator"] + "\n")

        return "\n".join(lines)

    def truncate_to_token_budget(self, max_tokens: int) -> RAGContext:
        """Keep whole ranked chunks within the complete rendered context's budget.

        Labels, names, separators and literal special-token-looking words all
        count. The shared tokenizer's byte bound also covers CJK when its
        assets are unavailable. Retrieval bounds the number of candidates.
        """
        if not self.chunks:
            return self
        result = replace(self, chunks=[])
        for chunk in self.chunks:
            result.chunks.append(chunk)
            if count_external_tokens(result.to_prompt_context()) > max_tokens:
                result.chunks.pop()
                break
        return result


async def _read_semantic_candidates(
    *,
    chunk_repo: RAGChunkRepository,
    user_id: UUID | None,
    space_ids: list[UUID],
    names: dict[UUID, str],
    vector: list[float],
    generation: EmbeddingGeneration,
    limit: int,
    min_score: float,
) -> list[tuple[UUID, RAGRetrievedChunk]]:
    """Detach only semantically admitted candidates from the short SQL snapshot."""
    try:
        results = await chunk_repo.search_by_similarity(
            user_id=user_id,
            space_ids=space_ids,
            query_embedding=vector,
            limit=limit * 3,
            embedding_model=generation.model,
        )
    except Exception:
        logger.exception("rag_semantic_search_failed", filter_model=generation.model)
        rag_retrieval_skipped_total.labels(reason="semantic_search_error").inc()
        raise
    return [
        (
            chunk.id,
            RAGRetrievedChunk(
                content=chunk.content,
                score=float(score),
                space_name=names.get(chunk.space_id, "Unknown"),
                original_filename=(chunk.metadata_ or {}).get("original_filename", "unknown"),
                chunk_index=chunk.chunk_index,
                document_id=str(chunk.document_id),
            ),
        )
        for chunk, score in results
        if score >= min_score
    ]


async def _score_candidates(
    candidates: list[tuple[UUID, RAGRetrievedChunk]],
    *,
    user_id: UUID | None,
    generation: EmbeddingGeneration,
    revisions: dict[UUID, int],
    query: str,
    bonus_weight: float,
) -> list[tuple[RAGRetrievedChunk, float]]:
    """Add the bounded lexical bonus outside SQL; it cannot admit or evict a candidate."""
    if not candidates:
        return []
    try:
        bonuses = await score_lexical_snapshot(
            user_id=user_id,
            generation=generation,
            revisions=revisions,
            query=query,
            candidate_ids={identity for identity, _ in candidates},
        )
    except CorpusChangedError:
        # The semantic snapshot remains valid. Never restart a provider call
        # merely because a cold lexical snapshot has already been superseded.
        logger.debug("rag_bm25_snapshot_changed")
        bonuses = {}
    except Exception:
        # A lexical outage degrades enrichment, never the semantic admission rule.
        logger.exception("rag_bm25_scoring_failed")
        bonuses = {}
    result: list[tuple[RAGRetrievedChunk, float]] = []
    for identity, candidate in candidates:
        score = candidate.score + bonus_weight * bonuses.get(identity, 0.0)
        result.append((replace(candidate, score=round(min(score, 1.0), 4)), score))
    return result


@dataclass(frozen=True)
class _ReadSpace:
    """Only the owned search scope survives the provider wait, with no attached ORM state."""

    id: UUID
    name: str
    generations: tuple[EmbeddingGeneration, ...]


async def _active_spaces(
    db: AsyncSession,
    user_id: UUID | None,
    system_only: bool,
    only_space_ids: frozenset[UUID] | None = None,
) -> list[_ReadSpace]:
    repository = RAGSpaceRepository(db)
    if system_only:
        rows = await repository.get_active_system_spaces()
    elif user_id is not None:
        rows = await repository.get_active_for_user(user_id, only_ids=only_space_ids)
    else:
        raise ValueError("user_id is required when system_only=False")
    if only_space_ids is not None and {row.id for row in rows} != only_space_ids:
        raise ValueError("A requested private space is unavailable")
    stored = await RAGGenerationRepository(db).stored_generations([row.id for row in rows])
    result: list[_ReadSpace] = []
    for row in rows:
        state = rebuild_of(row.embedding_rebuild)
        if state is not None:
            generations = state.serving
        else:
            generations = tuple(
                generation
                for generation in stored.get(row.id, [])
                if row.serving_embedding_model is None
                or generation.model == row.serving_embedding_model
            )
        result.append(_ReadSpace(row.id, row.name, generations))
    return result


def _group_spaces_by_generation(
    active_spaces: list[_ReadSpace],
) -> dict[EmbeddingGeneration, list[UUID]]:
    """The complete model identity and stable owned IDs define a query's generation."""
    groups: dict[EmbeddingGeneration, list[UUID]] = {}
    for space in active_spaces:
        for generation in space.generations:
            groups.setdefault(generation, []).append(space.id)
    for identities in groups.values():
        identities.sort()
    return groups


async def _consistent_search(
    active_spaces: list[_ReadSpace],
    *,
    user_id: UUID | None,
    system_only: bool,
    query: str,
    limit: int,
    min_score: float,
    bm25_bonus_weight: float,
    only_space_ids: frozenset[UUID] | None = None,
) -> tuple[list[_ReadSpace], list[tuple[RAGRetrievedChunk, float]], int]:
    """No SQL over the provider wait; metadata and chunks then share one short snapshot."""
    for _attempt in range(RAG_RETRIEVAL_SNAPSHOT_ATTEMPTS):
        groups = _group_spaces_by_generation(active_spaces)
        vectors = {
            generation: await embed_rag_query_cached(
                query, model=generation.model, dimensions=generation.dimensions
            )
            for generation in groups
        }
        async with get_db_context() as db:
            await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            refreshed = await _active_spaces(db, user_id, system_only, only_space_ids)
            if _group_spaces_by_generation(refreshed) != groups:
                active_spaces = refreshed
                continue
            revisions = await read_corpus_revisions(db, [space.id for space in refreshed])
            repository = RAGChunkRepository(db)
            names = {space.id: space.name for space in refreshed}
            candidates = {
                generation: await _read_semantic_candidates(
                    chunk_repo=repository,
                    user_id=None if system_only else user_id,
                    space_ids=identities,
                    names=names,
                    vector=vectors[generation],
                    generation=generation,
                    limit=limit,
                    min_score=min_score,
                )
                for generation, identities in groups.items()
            }
        # Nothing is held while the loader or CPU executor runs. A cold loader
        # verifies the exact revision in its own snapshot before reading texts.
        scored: list[tuple[RAGRetrievedChunk, float]] = []
        for generation, identities in groups.items():
            scored.extend(
                await _score_candidates(
                    candidates[generation],
                    user_id=None if system_only else user_id,
                    generation=generation,
                    revisions={identity: revisions[identity] for identity in identities},
                    query=query,
                    bonus_weight=bm25_bonus_weight,
                )
            )
        return refreshed, scored, len(groups)
    raise RuntimeError("RAG serving corpus changed throughout the bounded read")


def _validate_retrieval_scope(
    user_id: UUID | None,
    system_only: bool,
    only_space_ids: frozenset[UUID] | None,
) -> None:
    """A selected knowledge scope is meaningful only under a private owner."""
    if only_space_ids is not None and (system_only or user_id is None):
        raise ValueError("An explicit space scope requires a private owner")


def _observe_retrieval(
    context: RAGContext | None,
    source: str,
    limit: int,
    min_score: float,
    max_context_tokens: int,
    bm25_bonus_weight: float,
    run_id: str | None,
) -> None:
    """Offer the resolved search bounds and its actual cut without re-reading settings."""
    observe(
        "snapshot",
        "rag_retrieval",
        lambda: {
            "source": source,
            "availability": "used" if context is not None and context.chunks else "empty",
            "reason": "no_active_spaces" if context is None else None,
            "max_results": limit,
            "min_score": min_score,
            "max_context_tokens": max_context_tokens,
            "bm25_bonus_weight": bm25_bonus_weight,
            "spaces_searched": context.spaces_searched if context is not None else 0,
            "candidates": context.total_results if context is not None else 0,
            "chunks_returned": len(context.chunks) if context is not None else 0,
            "truncated": context is not None and len(context.chunks) < context.total_results,
        },
        run_id=run_id,
    )


async def retrieve_rag_context(
    user_id: UUID | None,
    query: str,
    system_only: bool = False,
    limit: int | None = None,
    min_score: float | None = None,
    max_context_tokens: int | None = None,
    session_id: str | None = None,
    conversation_id: str | None = None,
    run_id: str | None = None,
    only_space_ids: frozenset[UUID] | None = None,
) -> RAGContext | None:
    """
    Retrieve relevant RAG context for a user query.

    Performs hybrid search (semantic + BM25) across active spaces.
    Returns None if no active spaces or no relevant results.

    Args:
        user_id: User UUID for user spaces, or None for system spaces.
        query: User's query text.
        system_only: If True, search system spaces only (ignores user_id).
        limit: Max chunks to return (default from settings).
        min_score: Minimum hybrid score threshold (default from settings).
        max_context_tokens: Token budget for RAG context (default from settings).
        session_id: Session ID for embedding cost tracking.
        conversation_id: Conversation ID for embedding cost tracking.
        run_id: Optional run ID to merge embedding costs into the
            conversation's existing TrackingContext (MessageTokenSummary).
        only_space_ids: Restrict every read and consistency check to these active owned spaces.

    Returns:
        RAGContext with retrieved chunks, or None if nothing relevant
    """
    _validate_retrieval_scope(user_id, system_only, only_space_ids)
    limit = limit or settings.rag_spaces_retrieval_limit
    min_score = min_score if min_score is not None else settings.rag_spaces_retrieval_min_score
    max_context_tokens = max_context_tokens or settings.rag_spaces_max_context_tokens
    bm25_bonus_weight = settings.rag_spaces_bm25_bonus_weight

    retrieval_start = time.monotonic()
    async with get_db_context() as db:
        active_spaces = await _active_spaces(db, user_id, system_only, only_space_ids)
    context_type = "system" if system_only else "user"
    log_user_id = "system" if system_only else str(user_id)

    if not active_spaces:
        _observe_retrieval(
            None, context_type, limit, min_score, max_context_tokens, bm25_bonus_weight, run_id
        )
        logger.debug("rag_retrieval_no_active_spaces", user_id=log_user_id)
        if system_only:
            rag_system_retrieval_total.labels(has_results="false").inc()
        else:
            rag_retrieval_skipped_total.labels(reason="no_active_spaces").inc()
        return None

    # 2. Set embedding tracking context
    previous_context = get_embedding_context()
    embedding_user_id = "system" if system_only else str(user_id)
    set_embedding_context(
        user_id=embedding_user_id,
        session_id=session_id or ("system_rag_search" if system_only else "rag_search"),
        conversation_id=conversation_id,
        run_id=run_id,
    )

    try:
        active_spaces, scored_chunks, generations = await _consistent_search(
            active_spaces,
            user_id=user_id,
            system_only=system_only,
            query=query,
            limit=limit,
            min_score=min_score,
            bm25_bonus_weight=bm25_bonus_weight,
            only_space_ids=only_space_ids,
        )

        if not scored_chunks:
            logger.debug(
                "rag_retrieval_no_results",
                user_id=log_user_id,
                spaces_searched=len(active_spaces),
                generations=generations,
            )

        # Sort by hybrid score descending and take top N across all generations.
        scored_chunks.sort(key=lambda x: x[1], reverse=True)
        top_chunks = [chunk for chunk, _ in scored_chunks[:limit]]

        context = RAGContext(
            chunks=top_chunks,
            spaces_searched=len(active_spaces),
            total_results=len(scored_chunks),
            context_type=context_type,
        )

        # 4. Truncate to token budget
        context = context.truncate_to_token_budget(max_context_tokens)
        _observe_retrieval(
            context, context_type, limit, min_score, max_context_tokens, bm25_bonus_weight, run_id
        )

        # Prometheus metrics
        retrieval_duration = time.monotonic() - retrieval_start
        has_results = len(context.chunks) > 0
        if system_only:
            rag_system_retrieval_total.labels(has_results=str(has_results).lower()).inc()
        else:
            rag_retrieval_requests_total.labels(has_results=str(has_results).lower()).inc()
        rag_retrieval_duration_seconds.observe(retrieval_duration)
        rag_retrieval_chunks_returned.observe(len(context.chunks))
        # Note: search embedding token count tracked by GeminiRetrievalEmbeddings globally

        logger.info(
            "rag_retrieval_complete",
            user_id=log_user_id,
            system_only=system_only,
            spaces_searched=len(active_spaces),
            generations=generations,
            chunks_above_threshold=len(scored_chunks),
            chunks_returned=len(context.chunks),
        )

        return context

    finally:
        # A nested lookup must not erase its caller's accounting identity.
        restore_embedding_context(previous_context)
