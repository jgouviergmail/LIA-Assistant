"""
RAG Spaces embedding service using Google Gemini gemini-embedding-001.

Provides a lazy-initialized GeminiRetrievalEmbeddings instance with
automatic task_type handling (RETRIEVAL_QUERY for search, RETRIEVAL_DOCUMENT
for indexing). Token tracking is automatic via Prometheus metrics.

Phase: v1.15.0 — Gemini embedding migration for multilingual retrieval
Created: 2026-04-02
"""

from __future__ import annotations

import asyncio
import hashlib
import threading
import time

from src.core.config import settings
from src.core.constants import (
    RAG_QUERY_EMBEDDING_CACHE_MAX_SIZE,
    RAG_QUERY_EMBEDDING_CACHE_TTL_SECONDS,
)
from src.domains.rag_spaces.generations import EmbeddingGeneration, configured_generation
from src.infrastructure.llm.gemini_embeddings import (
    GeminiRetrievalEmbeddings,
    resolve_gemini_embedding_key,
)
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

_lock = threading.Lock()
_embeddings_by_model: dict[EmbeddingGeneration, GeminiRetrievalEmbeddings] = {}
_query_cache: dict[str, tuple[float, list[float]]] = {}
_query_inflight: dict[str, asyncio.Task[list[float]]] = {}
_query_epoch = 0


def get_rag_embeddings(
    generation: EmbeddingGeneration | None = None,
) -> GeminiRetrievalEmbeddings:
    """Capture/build a client for the complete model/dimension identity.

    Clients already held by an in-flight call keep that call's identity when
    configuration changes. New callers use their own captured generation.
    """
    identity = generation or configured_generation()
    with _lock:
        client = _embeddings_by_model.get(identity)
        if client is None:
            client = GeminiRetrievalEmbeddings(
                model=identity.model,
                key_resolver=resolve_gemini_embedding_key,
                output_dimensionality=identity.dimensions,
            )
            _embeddings_by_model[identity] = client
            logger.info(
                "rag_embeddings_initialized",
                model=identity.model,
                dimensions=identity.dimensions,
                provider="gemini",
            )
        return client


def get_rag_embeddings_for_model(
    model: str,
    dimensions: int | None = None,
) -> GeminiRetrievalEmbeddings:
    """Resolve a stored generation, never inherit new dimensions for its old model."""
    return get_rag_embeddings(
        EmbeddingGeneration(
            model=model,
            dimensions=(
                dimensions if dimensions is not None else settings.rag_spaces_embedding_dimensions
            ),
        )
    )


def reset_rag_embeddings() -> None:
    """Invalidate completed queries; already paid work retains its exact identity.

    Identical in-flight identities may still join rather than paying twice.
    The epoch prevents a pre-reset task from repopulating the cleared cache.
    Different dimensions can never share that task or a cached vector.
    """
    global _query_epoch
    with _lock:
        _embeddings_by_model.clear()
        _query_epoch += 1
    _query_cache.clear()
    logger.info("rag_embeddings_reset")


def _query_cache_key(text: str, model: str, dimensions: int) -> str:
    """Model and dimensionality both participate in cache/single-flight identity."""
    digest = hashlib.md5(text.encode("utf-8")).hexdigest()
    return f"{model}:{dimensions}:{digest}"


def _cleanup_query_cache() -> None:
    """Evict expired entries and enforce max cache size (lazy, non-blocking)."""
    now = time.monotonic()
    stale_keys = [
        k for k, (ts, _) in _query_cache.items() if now - ts > RAG_QUERY_EMBEDDING_CACHE_TTL_SECONDS
    ]
    for k in stale_keys:
        del _query_cache[k]

    while len(_query_cache) > RAG_QUERY_EMBEDDING_CACHE_MAX_SIZE:
        oldest_key = next(iter(_query_cache))
        del _query_cache[oldest_key]


async def _compute_query_embedding(
    key: str, query: str, model: str, dimensions: int, epoch: int
) -> list[float]:
    """Shared single-flight body: embed, cache on success, always deregister.

    Owning the cache-write and the in-flight cleanup here (not in the callers)
    lets the embed survive a caller's cancellation: callers await it through
    ``asyncio.shield`` (F016), so a local cancellation never destroys the shared
    computation for the other waiters. Policy when every waiter is cancelled: the
    task still runs to completion and populates the cache — the work is not
    wasted and a later identical query reuses it within the TTL. On failure the
    cache is left untouched (the ``finally`` only pops the in-flight entry), so
    the next caller retries with a fresh task.
    """
    try:
        vector = await get_rag_embeddings_for_model(model, dimensions).aembed_query(query)
        if len(vector) != dimensions:
            raise ValueError("Embedding provider returned a different vector dimension")
        if epoch == _query_epoch:
            _query_cache[key] = (time.monotonic(), vector)
        return vector
    finally:
        _query_inflight.pop(key, None)


def _drain_task_exception(task: asyncio.Task[list[float]]) -> None:
    """Retrieve a finished task's exception so a fully-abandoned embed (all
    waiters cancelled) does not emit 'Task exception was never retrieved'."""
    if not task.cancelled():
        task.exception()


async def embed_rag_query_cached(
    query: str,
    model: str | None = None,
    dimensions: int | None = None,
) -> list[float]:
    """Embed a RAG query with an in-process TTL cache and single-flight dedup.

    - Cache hit: returns the cached vector, no API call.
    - Concurrent identical queries (e.g. user-RAG + system-RAG retrievals of
      the same turn running in parallel): the second caller awaits the first
      caller's in-flight task instead of issuing a duplicate Gemini call.
    - Embedding cost tracking: attribution follows the caller that actually
      triggered the API call (only one call happens), via the
      EmbeddingTrackingContext set by that caller.

    Args:
        query: Query text to embed (task_type=RETRIEVAL_QUERY).
        model: Embedding model to use. None (default) uses the current settings
            model. Generational retrieval (AC-001) passes the served generation
            explicitly so a query is compared only against chunks of the SAME
            model. Cache and single-flight keys include both model and dimensions.
        dimensions: Stored generation width, or the configured width when omitted.

    Returns:
        Embedding vector for the query.
    """
    resolved_model = model or settings.rag_spaces_embedding_model
    resolved_dimensions = (
        dimensions if dimensions is not None else settings.rag_spaces_embedding_dimensions
    )
    key = _query_cache_key(query, resolved_model, resolved_dimensions)
    _cleanup_query_cache()

    cached = _query_cache.get(key)
    if cached is not None:
        logger.debug("rag_query_embedding_cache_hit", key=key[-12:])
        return cached[1]

    inflight = _query_inflight.get(key)
    if inflight is None:
        # The shared task owns the embed, the cache-write and its own in-flight
        # cleanup (see _compute_query_embedding).
        inflight = asyncio.create_task(
            _compute_query_embedding(key, query, resolved_model, resolved_dimensions, _query_epoch)
        )
        inflight.add_done_callback(_drain_task_exception)
        _query_inflight[key] = inflight
    else:
        logger.debug("rag_query_embedding_inflight_join", key=key[-12:])

    # shield: a local cancellation (initiator OR joiner) must NOT cancel the
    # shared embed for the other waiters (F016).
    return await asyncio.shield(inflight)
