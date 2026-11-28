"""Short SQL boundaries for serving identities, rebuild targets and atomic publication."""

from collections.abc import Sequence
from uuid import UUID, uuid4

import structlog
from sqlalchemy import Integer, delete, exists, func, or_, select, text, true, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    RAG_VECTOR_HNSW_MAX_DIMENSIONS,
    RAG_VECTOR_INDEX_PREFIX,
    RAG_VECTOR_MAX_DIMENSIONS,
)
from src.core.exceptions import BaseAPIException
from src.core.repository import BaseRepository
from src.domains.rag_spaces.generations import (
    EmbeddingGeneration,
    SpaceRebuild,
    configured_generation,
    rebuild_of,
)
from src.domains.rag_spaces.models import RAGChunk, RAGDocument, RAGDocumentStatus, RAGSpace
from src.domains.rag_spaces.source_worker_lease import SourceLeaseLost
from src.domains.rag_spaces.space_mutation import lock_owned_space

logger = structlog.get_logger(__name__)


class RAGGenerationRepository(BaseRepository[RAGSpace]):
    """The persisted rebuild, rather than a cache owner or changed environment, authorizes a flip."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, RAGSpace)

    async def stored_generations(
        self, space_ids: Sequence[UUID]
    ) -> dict[UUID, list[EmbeddingGeneration]]:
        """Read complete identities with one index seek per generation, not per passage.

        The strict tuple successor skips all duplicate passages in the compact
        generation index (ADR-150). A DISTINCT over vector_dims would detoast
        every vector even when all passages belong to one generation. Both
        terms keep the same explicit scope and share one PostgreSQL snapshot;
        no cached or separately maintained generation register can drift.
        """
        if not space_ids:
            return {}
        dimensions = func.vector_dims(RAGChunk.embedding, type_=Integer).label("dimensions")
        columns = (RAGChunk.space_id, RAGChunk.embedding_model, dimensions)
        first = select(*columns).where(RAGChunk.space_id.in_(space_ids)).order_by(*columns).limit(1)
        generations = first.cte("stored_generations", recursive=True)
        successor = (
            select(*columns)
            .where(
                RAGChunk.space_id.in_(space_ids),
                tuple_(*columns)
                > tuple_(
                    generations.c.space_id,
                    generations.c.embedding_model,
                    generations.c.dimensions,
                ),
            )
            .order_by(*columns)
            .limit(1)
            .lateral()
        )
        generations = generations.union_all(
            select(successor).select_from(generations.join(successor, true()))
        )
        rows = await self.db.execute(
            select(
                generations.c.space_id, generations.c.embedding_model, generations.c.dimensions
            ).order_by(
                generations.c.space_id, generations.c.embedding_model, generations.c.dimensions
            )
        )
        result: dict[UUID, list[EmbeddingGeneration]] = {}
        for space_id, model, dimensions in rows:
            result.setdefault(space_id, []).append(
                EmbeddingGeneration(model=model, dimensions=dimensions)
            )
        return result

    async def has_unfinished_rebuilds(self, space_ids: Sequence[UUID] | None = None) -> bool:
        """Read durable work directly; an informational Redis flag grants no movement authority."""
        statement = select(RAGSpace.id).where(
            or_(
                RAGSpace.embedding_rebuild.is_not(None),
                RAGSpace.serving_embedding_model.is_not(None),
            )
        )
        if space_ids is not None:
            statement = statement.where(RAGSpace.id.in_(space_ids))
        return await self.db.scalar(statement.limit(1)) is not None

    async def lock_parent(self, space_id: UUID) -> RAGSpace:
        """Follow the shared account-before-parent fence, before any document row lock."""
        owner = await self.db.scalar(select(RAGSpace.user_id).where(RAGSpace.id == space_id))
        if owner is not None:
            space = await lock_owned_space(self.db, owner, space_id)
        else:
            space = await self.db.scalar(
                select(RAGSpace)
                .where(RAGSpace.id == space_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        if space is None:
            raise SourceLeaseLost("Embedding parent no longer exists")
        return space

    async def processing_target(self, space_id: UUID) -> tuple[UUID | None, EmbeddingGeneration]:
        """Capture an immutable paid-work target without holding a lock across its provider call."""
        value = await self.db.scalar(
            select(RAGSpace.embedding_rebuild).where(RAGSpace.id == space_id)
        )
        state = rebuild_of(value)
        return (state.id, state.target) if state else (None, configured_generation())

    async def require_publication(
        self, space_id: UUID, attempt: UUID | None
    ) -> SpaceRebuild | None:
        """Refuse an old producer after a rebuild was started, changed or completed."""
        space = await self.lock_parent(space_id)
        state = rebuild_of(space.embedding_rebuild)
        if (state.id if state else None) != attempt:
            raise SourceLeaseLost("Embedding rebuild authority changed during processing")
        return state

    async def prepare(
        self, document_ids: Sequence[UUID], target: EmbeddingGeneration
    ) -> dict[UUID, SpaceRebuild]:
        """Pin actual serving data and record one immutable target per affected space.

        Same-target requests resume the existing attempt. A different target is
        refused before changing any document or generation. The caller owns the
        transaction and commits this together with its durable document requeue.
        """
        identities = list(
            await self.db.scalars(
                select(RAGSpace.id)
                .join(RAGDocument, RAGDocument.space_id == RAGSpace.id)
                .where(RAGDocument.id.in_(document_ids))
                .distinct()
                .order_by(RAGSpace.id)
            )
        )
        # Sorting account before space matches every per-account mutation fence.
        parents = list(
            (
                await self.db.execute(
                    select(RAGSpace.user_id, RAGSpace.id)
                    .where(RAGSpace.id.in_(identities))
                    .order_by(RAGSpace.user_id, RAGSpace.id)
                )
            ).all()
        )
        locked = [await self.lock_parent(identity) for _, identity in parents]
        stored = await self.stored_generations(identities)
        states: dict[UUID, SpaceRebuild] = {}
        for space in locked:
            state = rebuild_of(space.embedding_rebuild)
            if state is not None:
                if state.target != target:
                    raise BaseAPIException(
                        status_code=409,
                        detail={"code": "reindex_target_in_progress"},
                        log_event="rag_reindex_target_conflict",
                    )
                states[space.id] = state
                continue
            serving = stored.get(space.id, [])
            if space.serving_embedding_model is not None:
                serving = [g for g in serving if g.model == space.serving_embedding_model]
            state = SpaceRebuild(id=uuid4(), target=target, serving=tuple(serving))
            space.embedding_rebuild = state.model_dump(mode="json")
            states[space.id] = state
        await self.db.flush()
        return states

    async def incomplete_documents(self, space_id: UUID, state: SpaceRebuild) -> list[UUID]:
        """Every document must explicitly have completed this attempt, including same-model rebuilds."""
        has_target = exists(
            select(RAGChunk.id).where(
                RAGChunk.document_id == RAGDocument.id,
                RAGChunk.embedding_model == state.target.model,
                func.vector_dims(RAGChunk.embedding) == state.target.dimensions,
            )
        )
        return list(
            await self.db.scalars(
                select(RAGDocument.id)
                .where(
                    RAGDocument.space_id == space_id,
                    or_(
                        RAGDocument.status != RAGDocumentStatus.READY,
                        RAGDocument.embedding_rebuild_id.is_distinct_from(state.id),
                        ~has_target,
                    ),
                )
                .order_by(RAGDocument.id)
            )
        )

    async def discard_other_generations(self, space_id: UUID, target: EmbeddingGeneration) -> int:
        """Retire N only in the same transaction that publishes N+1."""
        result = await self.db.execute(
            delete(RAGChunk).where(
                RAGChunk.space_id == space_id,
                or_(
                    RAGChunk.embedding_model != target.model,
                    func.vector_dims(RAGChunk.embedding) != target.dimensions,
                ),
            )
        )
        return int(getattr(result, "rowcount", 0) or 0)


async def ensure_generation_index(db: AsyncSession, dimensions: int) -> None:
    """Create a full precision dimension-qualified index without deleting or rewriting vectors.

    pgvector's vector HNSW limit is independent of its storage limit. Larger
    vectors keep exact full precision search instead of silently quantizing it.
    Dimensions are validated before constructing the DDL type modifier.
    """
    if type(dimensions) is not int or not 1 <= dimensions <= RAG_VECTOR_MAX_DIMENSIONS:
        raise ValueError("Invalid pgvector dimensions")
    if dimensions > RAG_VECTOR_HNSW_MAX_DIMENSIONS:
        logger.info("rag_generation_uses_exact_search", dimensions=dimensions)
        return
    # Parallel HNSW allocates its graph in /dev/shm, which Docker bounds apart
    # from PostgreSQL's memory setting. Only this DDL transaction runs serially.
    await db.execute(text("SET LOCAL max_parallel_maintenance_workers = 0"))
    await db.execute(
        text(
            f"CREATE INDEX IF NOT EXISTS {RAG_VECTOR_INDEX_PREFIX}{dimensions} "
            f"ON rag_chunks USING hnsw ((embedding::vector({dimensions})) vector_cosine_ops) "
            f"WHERE vector_dims(embedding) = {dimensions}"
        )
    )
