"""Non-destructive RAG rebuilds with durable targets and token-owned progress.

The PostgreSQL space attempt owns its immutable target and serving identities.
Document leases own producers; publication and flips revalidate the attempt
under its row lock. Redis coalesces drainers only. Neither dimension changes
nor provider/cache failure withdraw N before N+1 is published and validated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import NotRequired, TypedDict
from uuid import UUID, uuid4

import structlog
from redis.asyncio import Redis
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces.embedding import reset_rag_embeddings
from src.domains.rag_spaces.generation_repository import (
    RAGGenerationRepository,
    ensure_generation_index,
)
from src.domains.rag_spaces.generations import EmbeddingGeneration, rebuild_of
from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus, RAGSpace
from src.domains.rag_spaces.processing import process_document
from src.domains.rag_spaces.repository import RAGChunkRepository, RAGDocumentRepository
from src.domains.rag_spaces.schemas import RAGReindexStatusResponse
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context
from src.infrastructure.locks.redis_claim import ClaimLost, held_claim, try_claim
from src.infrastructure.observability.metrics_rag_spaces import (
    rag_reindex_documents_total,
    rag_reindex_runs_total,
    rag_reindex_space_flips_total,
)

logger = structlog.get_logger(__name__)

REINDEX_FLAG_KEY = "rag_reindex_in_progress"
REINDEX_STATUS_KEY = "rag_reindex_status"
REINDEX_FINAL_STATUS_TTL_SECONDS = 3600

_WRITE_PROGRESS = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('set', KEYS[2], ARGV[2], 'EX', ARGV[3])
return 1
"""


class ReindexResponseData(TypedDict):
    """The existing API/operator response, with a precise internal contract."""

    message: str
    total_documents: int
    model_from: str | None
    model_to: str
    completed: NotRequired[bool]


class ReindexStatusData(TypedDict):
    """Cache details are informational; in_progress is read from PostgreSQL."""

    in_progress: bool
    started_at: str | None
    model_from: str | None
    model_to: str | None
    total_documents: int
    processed_documents: int
    failed_documents: int


@dataclass(frozen=True)
class _ReindexDocument:
    """Detached arguments: no ORM session survives the processing wait."""

    id: UUID
    space_id: UUID
    user_id: UUID
    filename: str
    original_filename: str
    content_type: str


async def _get_redis() -> Redis | None:
    """A cache outage cannot revoke a rebuild or its serving data."""
    try:
        return await get_redis_cache()
    except Exception:
        logger.debug("rag_reindex_cache_unavailable", exc_info=True)
        return None


async def _persist_reindex_intent(db: AsyncSession, document_ids: list[UUID], new_dims: int) -> int:
    """Commit serving identities, immutable targets and eligible requeues together.

    Every vector survives setup. A live source/document owner is left alone;
    the reaper queues its READY result after that claim ends. Same-target
    restarts reuse the attempt instead of requeueing its completed documents.
    """
    repository = RAGGenerationRepository(db)
    target = EmbeddingGeneration(model=settings.rag_spaces_embedding_model, dimensions=new_dims)
    try:
        states = await repository.prepare(document_ids, target)
        pending: set[UUID] = set()
        for space_id, state in states.items():
            pending.update(await repository.incomplete_documents(space_id, state))
        await ensure_generation_index(db, new_dims)
        requeued = await RAGJobsRepository(db).requeue_documents_for_reindex(
            [identity for identity in document_ids if identity in pending]
        )
        await db.commit()
        return requeued
    except BaseException:
        await db.rollback()
        raise


async def _flip_one_space_if_ready(
    db: AsyncSession,
    space_id: UUID,
    model_from: str,
    model_to: str,
    *,
    attempt_id: UUID | None = None,
) -> bool:
    """Lock and verify the exact attempt before retiring any serving vector.

    An already deployed legacy same-dimension rebuild can finish through its
    original pin. That pin is checked under the same row lock: an obsolete
    coordinator cannot clear a different one.
    """
    repository = RAGGenerationRepository(db)
    space = await repository.lock_parent(space_id)
    state = rebuild_of(space.embedding_rebuild)
    if state is None:
        if attempt_id is not None or space.serving_embedding_model != model_from:
            await db.commit()
            return False
        remaining = await RAGDocumentRepository(db).count_space_docs_not_on_generation(
            space_id, model_to
        )
        unfinished: list[UUID] = []
    else:
        if attempt_id != state.id or model_to != state.target.model:
            await db.commit()
            return False
        unfinished = await repository.incomplete_documents(space_id, state)
        remaining = len(unfinished)
    if remaining:
        if state is not None:
            await RAGJobsRepository(db).requeue_documents_for_reindex(
                unfinished, include_errors=False
            )
        await db.commit()
        rag_reindex_space_flips_total.labels(outcome="deferred").inc()
        return False
    if state is None:
        await RAGChunkRepository(db).delete_by_space_and_model(space_id, model_from)
    else:
        await repository.discard_other_generations(space_id, state.target)
        space.embedding_rebuild = None
    space.serving_embedding_model = None
    await db.commit()
    rag_reindex_space_flips_total.labels(outcome="flipped").inc()
    return True


async def flip_pinned_spaces_if_ready() -> None:
    """Resume persisted targets after a crash, even if the environment changed."""
    async with get_db_context() as db:
        rows = list(
            (
                await db.execute(
                    select(
                        RAGSpace.id, RAGSpace.serving_embedding_model, RAGSpace.embedding_rebuild
                    )
                    .where(
                        or_(
                            RAGSpace.embedding_rebuild.is_not(None),
                            RAGSpace.serving_embedding_model.is_not(None),
                        )
                    )
                    .order_by(RAGSpace.id)
                )
            ).all()
        )
        await db.commit()
        for identity, serving, value in rows:
            state = rebuild_of(value)
            target = state.target.model if state else settings.rag_spaces_embedding_model
            if state is None and serving == target:
                continue
            await _flip_one_space_if_ready(
                db, identity, serving or "", target, attempt_id=state.id if state else None
            )


async def _flip_completed_spaces(model_from: str, model_to: str) -> None:
    """Compatibility door for a legacy coordinator; every flip checks its pin."""
    async with get_db_context() as db:
        identities = list(
            await db.scalars(
                select(RAGSpace.id).where(RAGSpace.serving_embedding_model == model_from)
            )
        )
        await db.commit()
        for identity in identities:
            await _flip_one_space_if_ready(db, identity, model_from, model_to)


async def start_reindexation(
    db: AsyncSession, *, run_in_background: bool = True
) -> ReindexResponseData:
    """Persist work first, then coalesce its drain without holding SQL over Redis."""
    documents = await RAGDocumentRepository(db).get_all_for_reindex()
    detached = [
        _ReindexDocument(
            doc.id, doc.space_id, doc.user_id, doc.filename, doc.original_filename, doc.content_type
        )
        for doc in documents
        if doc.user_id is not None
    ]
    models = {doc.embedding_model for doc in documents if doc.embedding_model is not None}
    model_from = next(iter(models)) if len(models) == 1 else None
    model_to = settings.rag_spaces_embedding_model
    response: ReindexResponseData = {
        "message": (
            f"Reindexation started for {len(detached)} documents"
            if detached
            else "No documents to reindex"
        ),
        "total_documents": len(detached),
        "model_from": model_from,
        "model_to": model_to,
    }
    if not detached:
        await db.commit()
        response["completed"] = True
        return response
    await _persist_reindex_intent(
        db, [doc.id for doc in detached], settings.rag_spaces_embedding_dimensions
    )
    reset_rag_embeddings()
    redis = await _get_redis()
    token = uuid4().hex
    if redis is not None:
        try:
            if not await try_claim(
                redis, REINDEX_FLAG_KEY, token, ttl_seconds=settings.rag_reindex_lock_ttl_seconds
            ):
                response["message"] = "Reindexation already in progress"
                return response
        except Exception:
            logger.warning("rag_reindex_cache_claim_unavailable")
            redis = None
    progress = RAGReindexStatusResponse(
        in_progress=True,
        started_at=datetime.now(UTC).isoformat(),
        model_from=model_from,
        model_to=model_to,
        total_documents=len(detached),
    )
    work = _reindex_all_documents(detached, redis, token, progress)
    if run_in_background:
        safe_fire_and_forget(work, name="rag_reindex_all")
    else:
        response["completed"] = await work
    return response


async def _write_progress(
    redis: Redis | None, token: str, progress: RAGReindexStatusResponse
) -> None:
    """A stale drainer cannot overwrite its successor's progress."""
    if redis is None:
        return
    ttl = (
        settings.rag_reindex_lock_ttl_seconds
        if progress.in_progress
        else REINDEX_FINAL_STATUS_TTL_SECONDS
    )
    if not await redis.eval(
        _WRITE_PROGRESS,
        2,
        REINDEX_FLAG_KEY,
        REINDEX_STATUS_KEY,
        token,
        progress.model_dump_json(),
        ttl,
    ):
        raise ClaimLost(REINDEX_FLAG_KEY, "ownership_lost")


async def _reprocess_one_document(document: _ReindexDocument) -> bool | None:
    """True is publication, False an explicit failure, None unfinished owned work."""
    succeeded = await process_document(
        document_id=document.id,
        space_id=document.space_id,
        user_id=document.user_id,
        filename=document.filename,
        original_filename=document.original_filename,
        content_type=document.content_type,
    )
    if succeeded:
        return True
    async with get_db_context() as db:
        status = await db.scalar(select(RAGDocument.status).where(RAGDocument.id == document.id))
    return False if status == RAGDocumentStatus.ERROR else None


async def _drain_documents(
    documents: list[_ReindexDocument],
    redis: Redis | None,
    token: str,
    progress: RAGReindexStatusResponse,
) -> bool:
    """Durable space attempts and document leases fence effects independently of Redis."""
    await _write_progress(redis, token, progress)
    for document in documents:
        outcome = await _reprocess_one_document(document)
        if outcome is True:
            progress.processed_documents += 1
            rag_reindex_documents_total.labels(status="success").inc()
        elif outcome is False:
            progress.failed_documents += 1
            rag_reindex_documents_total.labels(status="error").inc()
        await _write_progress(redis, token, progress)
    await flip_pinned_spaces_if_ready()
    async with get_db_context() as db:
        unfinished = await RAGGenerationRepository(db).has_unfinished_rebuilds(
            sorted({document.space_id for document in documents})
        )
    progress.in_progress = unfinished
    await _write_progress(redis, token, progress)
    not_processed = (
        progress.total_documents - progress.processed_documents - progress.failed_documents
    )
    run_outcome = (
        "completed" if not unfinished else "failed" if progress.failed_documents else "deferred"
    )
    rag_reindex_runs_total.labels(status=run_outcome).inc()
    logger.info(
        "rag_reindex_drain_finished",
        processed=progress.processed_documents,
        failed=progress.failed_documents,
        not_processed=not_processed,
        unfinished=unfinished,
    )
    # A previous owner may have published every document before crashing at
    # the flip. Only durable state decides completion; this drainer's counters
    # cannot distinguish that successful recovery from contended pending work.
    return not unfinished


async def _reindex_all_documents(
    documents: list[_ReindexDocument],
    redis: Redis | None,
    token: str,
    progress: RAGReindexStatusResponse,
) -> bool:
    """A joined keeper covers the whole provider wait and stops a lost drainer."""
    rag_reindex_runs_total.labels(status="started").inc()
    try:
        if redis is None:
            return await _drain_documents(documents, None, token, progress)
        else:
            async with held_claim(
                redis, REINDEX_FLAG_KEY, token, ttl_seconds=settings.rag_reindex_lock_ttl_seconds
            ):
                return await _drain_documents(documents, redis, token, progress)
    except ClaimLost as error:
        logger.warning("rag_reindex_drainer_claim_lost", reason=error.reason)
        return False


async def get_reindex_status() -> ReindexStatusData:
    """An expired cache is never proof that a durable rebuild ended."""
    redis = await _get_redis()
    result = RAGReindexStatusResponse(in_progress=False)
    if redis is not None:
        try:
            value = await redis.get(REINDEX_STATUS_KEY)
            if value is not None:
                result = RAGReindexStatusResponse.model_validate_json(value)
        except Exception:
            logger.warning("rag_reindex_progress_unavailable")
    async with get_db_context() as db:
        result.in_progress = await RAGGenerationRepository(db).has_unfinished_rebuilds()
    return {
        "in_progress": result.in_progress,
        "started_at": result.started_at,
        "model_from": result.model_from,
        "model_to": result.model_to,
        "total_documents": result.total_documents,
        "processed_documents": result.processed_documents,
        "failed_documents": result.failed_documents,
    }
