"""
RAG Spaces retrieval service.

Performs hybrid search (semantic + a bounded lexical bonus) across user's
active spaces or system spaces, and returns formatted context for prompt
injection. Both roads read ONE short REPEATABLE READ snapshot (ADR-242), and so
do the candidates read beside the admitted passages when a reranking asks: the
lexical best, and the nearest passages of the first documents admitted
(``rerank_offer``, ``document_candidates``).

Supports two modes:
- User mode: searches user-owned spaces (default)
- System mode: searches system spaces (FAQ, app knowledge) via system_only=True

Standalone service importable from any LangGraph node.

Phase: evolution — RAG Spaces (User Knowledge Documents)
Created: 2026-03-14
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    RAG_DOCUMENT_CANDIDATE_DOCUMENTS,
    RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT,
    RAG_LEXICAL_CANDIDATES,
    RAG_RETRIEVAL_SNAPSHOT_ATTEMPTS,
    RAG_SEMANTIC_POOL_FACTOR,
)
from src.core.debug_observation import observe
from src.domains.rag_spaces.coverage import CorpusSizes, coverage_of, snapshot_sizes
from src.domains.rag_spaces.document_candidates import best_documents, nearest_in_documents
from src.domains.rag_spaces.embedding import embed_rag_query_cached
from src.domains.rag_spaces.generation_repository import RAGGenerationRepository
from src.domains.rag_spaces.generations import EmbeddingGeneration, rebuild_of
from src.domains.rag_spaces.jev_rerank import CandidateRoad
from src.domains.rag_spaces.lexical import LexicalScope, LexicalScores, score_lexical
from src.domains.rag_spaces.mail_provenance import governing_header
from src.domains.rag_spaces.models import RAGChunk
from src.domains.rag_spaces.repository import RAGChunkRepository, RAGSpaceRepository
from src.domains.rag_spaces.rerank_offer import (
    Beside,
    brought_by_documents,
    matched_count,
    merged,
    ordered,
    reranking_asks,
    search_rerank_plan,
)
from src.domains.rag_spaces.retrieved_context import RAGContext, RAGRetrievedChunk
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
            limit=limit * RAG_SEMANTIC_POOL_FACTOR,
            embedding_model=generation.model,
        )
    except Exception:
        logger.exception("rag_semantic_search_failed", filter_model=generation.model)
        rag_retrieval_skipped_total.labels(reason="semantic_search_error").inc()
        raise
    return [_retrieved(chunk, score, names) for chunk, score in results if score >= min_score]


def _retrieved(
    chunk: RAGChunk, score: float, names: Mapping[UUID, str]
) -> tuple[UUID, RAGRetrievedChunk]:
    """A stored passage detached from the snapshot, with its similarity."""
    return (
        chunk.id,
        RAGRetrievedChunk(
            content=chunk.content,
            score=float(score),
            space_name=names.get(chunk.space_id, "Unknown"),
            original_filename=(chunk.metadata_ or {}).get("original_filename", "unknown"),
            chunk_index=chunk.chunk_index,
            document_id=str(chunk.document_id),
            chunk_id=chunk.id,
        ),
    )


def _score_candidates(
    candidates: list[tuple[UUID, RAGRetrievedChunk]],
    bonuses: Mapping[UUID, float],
    bonus_weight: float,
) -> list[tuple[RAGRetrievedChunk, float]]:
    """Add the bounded lexical bonus; it cannot admit or evict a candidate.

    Returns each candidate with its published score (rounded, at most 1.0) and
    the exact fused value the ranking sorts on.
    """
    result: list[tuple[RAGRetrievedChunk, float]] = []
    for identity, candidate in candidates:
        score = candidate.score + bonus_weight * bonuses.get(identity, 0.0)
        result.append((replace(candidate, score=round(min(score, 1.0), 4)), score))
    return result


async def _lexical_road(
    db: AsyncSession,
    scope: LexicalScope,
    query: str,
    candidates: list[tuple[UUID, RAGRetrievedChunk]],
    keep: int,
) -> LexicalScores:
    """Score the rare words in the semantic snapshot, under a savepoint.

    The candidates' bonuses, and the scope's ``keep`` best passages (the lexical
    candidates a reranking is offered). A lexical failure degrades enrichment, never
    the semantic admission rule: its savepoint is rolled back, the snapshot keeps
    serving, and only the error's type is logged (an SQL error's text quotes the
    question's words, ADR-317).
    """
    try:
        async with db.begin_nested():
            return await score_lexical(
                db, scope, query, [identity for identity, _ in candidates], keep=keep
            )
    except Exception as error:
        logger.warning("rag_lexical_scoring_failed", error_type=type(error).__name__)
        return LexicalScores(bonuses={}, best=())


async def _lexical_candidates(
    repository: RAGChunkRepository,
    read: _GenerationRead,
    best: Sequence[UUID],
    semantic: list[tuple[UUID, RAGRetrievedChunk]],
) -> list[tuple[RAGChunk, float]]:
    """The lexical best the semantic road did not admit, each with its similarity, in the
    lexical order."""
    held = {identity for identity, _ in semantic}
    wanted = [identity for identity in best if identity not in held]
    found = {
        chunk.id: (chunk, score)
        for chunk, score in await repository.similarity_of(
            wanted, read.vector, read.generation.model
        )
    }
    return [found[identity] for identity in wanted if identity in found]


async def _document_candidates(
    db: AsyncSession,
    read: _GenerationRead,
    semantic: list[tuple[UUID, RAGRetrievedChunk]],
    lexical: Sequence[RAGRetrievedChunk],
) -> list[tuple[RAGChunk, float]]:
    """The nearest passages of the first documents admitted that the search does not hold,
    each document in turn. Nothing admitted names no document, and then nothing is read."""
    documents = best_documents(
        (chunk.document_id for _, chunk in semantic), RAG_DOCUMENT_CANDIDATE_DOCUMENTS
    )
    if not documents:
        return []
    held = {identity for identity, _ in semantic}
    held |= {chunk.chunk_id for chunk in lexical if chunk.chunk_id}
    return await nearest_in_documents(
        db,
        user_id=read.owner,
        space_ids=read.identities,
        documents=[UUID(document) for document in documents],
        vector=read.vector,
        model=read.generation.model,
        held=held,
        per_document=RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT,
    )


async def _beside(
    db: AsyncSession,
    repository: RAGChunkRepository,
    read: _GenerationRead,
    road: CandidateRoad,
    find: Callable[[], Awaitable[list[tuple[RAGChunk, float]]]],
    names: Mapping[UUID, str],
    facts: SearchFacts,
) -> tuple[RAGRetrievedChunk, ...]:
    """What one road finds beside the admitted passages, ready to be offered.

    Offered to a reranking only, never served in the shipped order. An enrichment: any of
    its reads failing costs the search that road alone. Its savepoint is rolled back, the
    snapshot keeps serving, and only the error's type is logged (an SQL error's text
    quotes the question's vector, ADR-317).
    """
    try:
        async with db.begin_nested():
            passages = [_retrieved(chunk, score, names) for chunk, score in await find()]
            labelled = await _label_mail_candidates(repository, read.generation, passages, facts)
    except Exception as error:
        logger.warning(
            "rag_rerank_candidates_failed", road=road.value, error_type=type(error).__name__
        )
        return ()
    return tuple(chunk for _, chunk in labelled)


def dimension_is_ambiguous(
    stored: Sequence[EmbeddingGeneration], generation: EmbeddingGeneration
) -> bool:
    """Whether a space stores another generation under the same model name.

    Only then does the lexical road need the dimension predicate, which reads
    every vector of its scope.
    """
    return any(
        other.model == generation.model and other.dimensions != generation.dimensions
        for other in stored
    )


@dataclass(frozen=True)
class ReadSpace:
    """Only the owned search scope survives the provider wait, with no attached ORM state."""

    id: UUID
    name: str
    generations: tuple[EmbeddingGeneration, ...]
    #: Every generation the space stores, served or not, read in the same snapshot.
    stored: tuple[EmbeddingGeneration, ...] = ()


@dataclass
class SearchFacts:
    """What a search learns beside its passages: where its time went, in milliseconds,
    how many mail candidates it labelled with their message, whether a generation's pool
    came back full of admitted passages (more may match), and the sizes its coverage is
    counted from, read in its snapshot."""

    embed_ms: float = 0.0
    database_ms: float = 0.0
    lexical_ms: float = 0.0
    mail_candidates: int = 0
    mail_labelled: int = 0
    pool_full: bool = False
    sizes: CorpusSizes = field(default_factory=CorpusSizes)


async def _label_mail_candidates(
    repository: RAGChunkRepository,
    generation: EmbeddingGeneration,
    candidates: list[tuple[UUID, RAGRetrievedChunk]],
    facts: SearchFacts,
) -> list[tuple[UUID, RAGRetrievedChunk]]:
    """Name each mail candidate's message, from the stored passages, in the snapshot.

    Two indexed reads at most: which candidates' documents are followed mail threads,
    then those threads' passages that carry a message header (ADR-262 amendment
    2026-12-21). Any other document passes untouched.
    """
    documents = {UUID(chunk.document_id) for _, chunk in candidates if chunk.document_id}
    mail = await repository.mail_document_ids(documents) if documents else set()
    if not mail:
        return candidates
    headers = await repository.header_passages(mail, generation.model)
    labelled: list[tuple[UUID, RAGRetrievedChunk]] = []
    for identity, chunk in candidates:
        document = UUID(chunk.document_id) if chunk.document_id else None
        if document is None or document not in mail:
            labelled.append((identity, chunk))
            continue
        earlier = [text for index, text in headers.get(document, []) if index < chunk.chunk_index]
        provenance = governing_header(chunk.content, earlier)
        facts.mail_candidates += 1
        facts.mail_labelled += provenance is not None
        labelled.append((identity, replace(chunk, provenance=provenance)))
    return labelled


async def read_active_spaces(
    db: AsyncSession,
    user_id: UUID | None,
    system_only: bool,
    only_space_ids: frozenset[UUID] | None = None,
) -> list[ReadSpace]:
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
    result: list[ReadSpace] = []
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
        result.append(ReadSpace(row.id, row.name, generations, tuple(stored.get(row.id, []))))
    return result


def spaces_by_generation(
    active_spaces: list[ReadSpace],
) -> dict[EmbeddingGeneration, list[UUID]]:
    """The complete model identity and stable owned IDs define a query's generation."""
    groups: dict[EmbeddingGeneration, list[UUID]] = {}
    for space in active_spaces:
        for generation in space.generations:
            groups.setdefault(generation, []).append(space.id)
    for identities in groups.values():
        identities.sort()
    return groups


def _lexical_scope(
    owner: UUID | None,
    generation: EmbeddingGeneration,
    identities: list[UUID],
    spaces: list[ReadSpace],
) -> LexicalScope:
    """The lexical road reads where the semantic search read: owner, spaces, generation."""
    grouped = set(identities)
    ambiguous = any(
        dimension_is_ambiguous(space.stored, generation) for space in spaces if space.id in grouped
    )
    return LexicalScope(
        user_id=owner,
        space_ids=tuple(identities),
        model=generation.model,
        dimensions=generation.dimensions if ambiguous else None,
    )


@dataclass(frozen=True, slots=True)
class _GenerationRead:
    """What one generation's read needs beside its session: where, what, and how."""

    owner: UUID | None
    generation: EmbeddingGeneration
    identities: list[UUID]
    spaces: list[ReadSpace]
    vector: list[float]
    query: str
    limit: int
    min_score: float
    #: The lexical bonus's weight; 0 asks no bonus.
    bonus_weight: float
    #: Whether a reranking asks: only then are candidates read beside the admitted passages.
    reranked: bool


async def _read_generation(
    db: AsyncSession, repository: RAGChunkRepository, read: _GenerationRead, facts: SearchFacts
) -> tuple[list[tuple[RAGRetrievedChunk, float]], Beside]:
    """One generation's admitted passages with their fused score, and the candidates a
    reranking is offered beside them."""
    names = {space.id: space.name for space in read.spaces}
    candidates = await _read_semantic_candidates(
        chunk_repo=repository,
        user_id=read.owner,
        space_ids=read.identities,
        names=names,
        vector=read.vector,
        generation=read.generation,
        limit=read.limit,
        min_score=read.min_score,
    )
    facts.pool_full |= len(candidates) >= read.limit * RAG_SEMANTIC_POOL_FACTOR
    candidates = await _label_mail_candidates(repository, read.generation, candidates, facts)
    if not read.reranked and not (candidates and read.bonus_weight > 0):
        return _score_candidates(candidates, {}, read.bonus_weight), Beside()
    started = time.monotonic()
    scope = _lexical_scope(read.owner, read.generation, read.identities, read.spaces)
    # The bonuses alone need the scope's best score: one passage gives it.
    keep = RAG_LEXICAL_CANDIDATES if read.reranked else 1
    road = await _lexical_road(db, scope, read.query, candidates, keep)
    lexical: tuple[RAGRetrievedChunk, ...] = ()
    if read.reranked:
        lexical = await _beside(
            db,
            repository,
            read,
            CandidateRoad.LEXICAL,
            lambda: _lexical_candidates(repository, read, road.best, candidates),
            names,
            facts,
        )
    facts.lexical_ms += (time.monotonic() - started) * 1000
    scored = _score_candidates(candidates, road.bonuses, read.bonus_weight)
    if not read.reranked:
        return scored, Beside()
    documents = await _beside(
        db,
        repository,
        read,
        CandidateRoad.DOCUMENT,
        lambda: _document_candidates(db, read, candidates, lexical),
        names,
        facts,
    )
    return scored, Beside(lexical=lexical, documents=documents)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One consistent reading of the spaces: a session inside its snapshot, the spaces read
    in it, grouped by the generation they serve, and the query's vector for each."""

    db: AsyncSession
    spaces: list[ReadSpace]
    groups: dict[EmbeddingGeneration, list[UUID]]
    vectors: dict[EmbeddingGeneration, list[float]]


async def read_consistently[T](
    active_spaces: list[ReadSpace],
    read: Callable[[Snapshot], Awaitable[T]],
    *,
    user_id: UUID | None,
    system_only: bool,
    query: str,
    only_space_ids: frozenset[UUID] | None,
    facts: SearchFacts,
) -> tuple[list[ReadSpace], T, int]:
    """No SQL over the provider wait; the spaces and what ``read`` reads share one snapshot.

    The query is embedded once per generation the spaces serve, with no session open. The
    spaces are then read again inside a REPEATABLE READ snapshot, and ``read`` runs in it
    only if they still serve the generations the query was embedded for. One discipline for
    the passage search and for the ranking of documents (``document_listing``).

    Returns the spaces read, what ``read`` returned, and the number of generations.
    """
    for _attempt in range(RAG_RETRIEVAL_SNAPSHOT_ATTEMPTS):
        groups = spaces_by_generation(active_spaces)
        started = time.monotonic()
        vectors = {
            generation: await embed_rag_query_cached(
                query, model=generation.model, dimensions=generation.dimensions
            )
            for generation in groups
        }
        facts.embed_ms += (time.monotonic() - started) * 1000
        started = time.monotonic()
        async with get_db_context() as db:
            await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            refreshed = await read_active_spaces(db, user_id, system_only, only_space_ids)
            if spaces_by_generation(refreshed) != groups:
                active_spaces = refreshed
                facts.database_ms += (time.monotonic() - started) * 1000
                continue
            found = await read(Snapshot(db, refreshed, groups, vectors))
        facts.database_ms += (time.monotonic() - started) * 1000
        return refreshed, found, len(groups)
    raise RuntimeError("RAG serving corpus changed throughout the bounded read")


async def _consistent_search(
    active_spaces: list[ReadSpace],
    *,
    user_id: UUID | None,
    system_only: bool,
    query: str,
    limit: int,
    min_score: float,
    bm25_bonus_weight: float,
    only_space_ids: frozenset[UUID] | None = None,
    reranked: bool = False,
) -> tuple[
    list[ReadSpace],
    list[tuple[RAGRetrievedChunk, float]],
    Beside,
    int,
    SearchFacts,
]:
    """Spaces, passages and their words share one snapshot (``read_consistently``).

    Returns the spaces read, the admitted passages with their fused score, the candidates
    a reranking is offered beside them (none unless ``reranked``), the number of
    generations, and the search's facts.
    """
    owner = None if system_only else user_id
    facts = SearchFacts()

    async def read(snapshot: Snapshot) -> tuple[list[tuple[RAGRetrievedChunk, float]], Beside]:
        repository = RAGChunkRepository(snapshot.db)
        scored: list[tuple[RAGRetrievedChunk, float]] = []
        parts: list[Beside] = []
        for generation, identities in snapshot.groups.items():
            part, more = await _read_generation(
                snapshot.db,
                repository,
                _GenerationRead(
                    owner=owner,
                    generation=generation,
                    identities=identities,
                    spaces=snapshot.spaces,
                    vector=snapshot.vectors[generation],
                    query=query,
                    limit=limit,
                    min_score=min_score,
                    bonus_weight=bm25_bonus_weight,
                    reranked=reranked,
                ),
                facts,
            )
            scored.extend(part)
            parts.append(more)
        beside = merged(parts)
        if owner is not None:
            # What the result will say it covers is counted here, beside its passages.
            found = [*(chunk for chunk, _ in scored), *beside.lexical, *beside.documents]
            facts.sizes = await snapshot_sizes(snapshot.db, owner, found)
        return scored, beside

    refreshed, (scored, beside), generations = await read_consistently(
        active_spaces,
        read,
        user_id=user_id,
        system_only=system_only,
        query=query,
        only_space_ids=only_space_ids,
        facts=facts,
    )
    return refreshed, scored, beside, generations, facts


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


def _count_retrieval(system_only: bool, served: int, started: float) -> None:
    """A search that ran, in the metrics: its family, whether it served, how long, how many.

    The embedding's tokens are counted by the embedding client itself.
    """
    family = rag_system_retrieval_total if system_only else rag_retrieval_requests_total
    family.labels(has_results=str(served > 0).lower()).inc()
    rag_retrieval_duration_seconds.observe(time.monotonic() - started)
    rag_retrieval_chunks_returned.observe(served)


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
    *,
    unasked: bool = False,
) -> RAGContext | None:
    """
    Retrieve relevant RAG context for a user query.

    Performs hybrid search (semantic + the rare-word bonus) across active spaces.
    Returns None if no active spaces or no relevant results.

    A reranking never leaves out a passage a search admitted. Only passages nobody asked
    for have to earn their place: a caller adding them to a message on its own says so
    (``unasked``), and the reranking's floor then applies to them.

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
        unasked: Whether the context is added to a message that asked for nothing — the
            documents a message is given on its own — rather than searched because a turn
            or a person asked. A fact the caller declares; nothing is inferred when it
            says nothing, and a search then loses none of the passages it admitted.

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
        active_spaces = await read_active_spaces(db, user_id, system_only, only_space_ids)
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
        plan = await search_rerank_plan(user_id, system_only)
        active_spaces, scored_chunks, beside, generations, facts = await _consistent_search(
            active_spaces,
            user_id=user_id,
            system_only=system_only,
            query=query,
            limit=limit,
            min_score=min_score,
            bm25_bonus_weight=bm25_bonus_weight,
            only_space_ids=only_space_ids,
            reranked=reranking_asks(plan),
        )

        if not scored_chunks:
            logger.debug(
                "rag_retrieval_no_results",
                user_id=log_user_id,
                spaces_searched=len(active_spaces),
                generations=generations,
            )

        # Sort by hybrid score descending across all generations: the shipped order, which
        # a reranking may replace (``rerank_offer``), then the top N. A reranking leaves an
        # admitted passage out of an unasked context alone (ADR-325 amendment 2026-12-23).
        scored_chunks.sort(key=lambda x: x[1], reverse=True)
        shipped = [chunk for chunk, _ in scored_chunks]
        served = await ordered(
            plan, user_id, run_id, query, shipped, beside, limit, unasked=unasked
        )

        context = RAGContext(
            chunks=served[:limit],
            spaces_searched=len(active_spaces),
            total_results=len(served),
            context_type=context_type,
        )

        # 4. Truncate to token budget, then say what the served passages cover: the budget
        # chooses the passages on their own words, as it did before a coverage was said.
        context = context.truncate_to_token_budget(max_context_tokens)
        if not system_only:
            coverage = coverage_of(
                context.chunks,
                facts.sizes,
                matched=matched_count(shipped, served),
                more_may_match=facts.pool_full,
            )
            context = replace(context, coverage=coverage)
        _observe_retrieval(
            context, context_type, limit, min_score, max_context_tokens, bm25_bonus_weight, run_id
        )

        _count_retrieval(system_only, len(context.chunks), retrieval_start)
        logger.info(
            "rag_retrieval_complete",
            user_id=log_user_id,
            system_only=system_only,
            spaces_searched=len(active_spaces),
            generations=generations,
            chunks_above_threshold=len(scored_chunks),
            chunks_returned=len(context.chunks),
            document_candidates_returned=brought_by_documents(beside, context.chunks),
            embed_ms=round(facts.embed_ms),
            database_ms=round(facts.database_ms),
            lexical_ms=round(facts.lexical_ms),
            mail_candidates=facts.mail_candidates,
            mail_labelled=facts.mail_labelled,
        )

        return context

    finally:
        # A nested lookup must not erase its caller's accounting identity.
        restore_embedding_context(previous_context)
