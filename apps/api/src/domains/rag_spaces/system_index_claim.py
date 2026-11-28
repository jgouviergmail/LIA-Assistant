"""A committed system rebuild owner; no database lock spans an embedding call."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import DateTime, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.rag_spaces.generation_repository import (
    RAGGenerationRepository,
    ensure_generation_index,
)
from src.domains.rag_spaces.generations import EmbeddingGeneration, SpaceRebuild, rebuild_of
from src.domains.rag_spaces.models import RAGSpace
from src.domains.rag_spaces.repository import RAGSpaceRepository
from src.domains.rag_spaces.source_worker_lease import SourceLeaseLost
from src.infrastructure.database.session import get_db_context


@dataclass(frozen=True, slots=True)
class SystemIndexClaim:
    """An immutable target, its serving predecessor and one unique SQL owner."""

    space_id: UUID
    rebuild: SpaceRebuild

    @classmethod
    async def take(
        cls, db: AsyncSession, space_id: UUID, target: EmbeddingGeneration
    ) -> SystemIndexClaim | None:
        """Commit a new owner, declining any locked or unexpired system build.

        An expired owner can be replaced: every later publication locks this
        same row and compares the unique token. Metadata without a lease is
        deliberately not treated as abandoned work from an unknown producer.
        """
        space = await RAGSpaceRepository(db).claim_system_space_for_reindex(space_id)
        if space is None:
            await db.rollback()
            return None
        now = (
            await db.execute(select(func.clock_timestamp(type_=DateTime(timezone=True))))
        ).scalar_one()
        state = rebuild_of(space.embedding_rebuild)
        if state is not None and (
            space.system_index_lease_expires_at is None or space.system_index_lease_expires_at > now
        ):
            await db.commit()
            return None
        stored = await RAGGenerationRepository(db).stored_generations([space_id])
        state = SpaceRebuild(id=uuid4(), target=target, serving=tuple(stored.get(space_id, [])))
        await ensure_generation_index(db, target.dimensions)
        space.embedding_rebuild = state.model_dump(mode="json")
        # DDL may have waited. The lease starts when ownership is ready to commit.
        space.system_index_lease_expires_at = await db.scalar(
            select(func.clock_timestamp() + timedelta(seconds=settings.rag_job_lease_ttl_seconds))
        )
        await db.commit()
        return cls(space_id, state)

    async def renew(self) -> None:
        """Extend only this unexpired token on an independent, short transaction."""
        async with get_db_context() as db:
            renewed = await db.scalar(
                update(RAGSpace)
                .where(
                    RAGSpace.id == self.space_id,
                    RAGSpace.is_system.is_(True),
                    RAGSpace.embedding_rebuild["id"].astext == str(self.rebuild.id),
                    RAGSpace.system_index_lease_expires_at > func.clock_timestamp(),
                )
                .values(
                    system_index_lease_expires_at=func.clock_timestamp()
                    + timedelta(seconds=settings.rag_job_lease_ttl_seconds),
                    updated_at=RAGSpace.updated_at,
                )
                .returning(RAGSpace.id)
            )
            if renewed is None:
                raise SourceLeaseLost("System indexing claim expired or changed")

    async def require(self, db: AsyncSession) -> RAGSpace:
        """Fence the publication transaction on the current, unexpired owner.

        The row lock prevents a successor from acquiring between this check
        and the atomic corpus swap. No provider call occurs in that interval.
        """
        space = await db.scalar(
            select(RAGSpace)
            .where(
                RAGSpace.id == self.space_id,
                RAGSpace.is_system.is_(True),
                RAGSpace.embedding_rebuild["id"].astext == str(self.rebuild.id),
                RAGSpace.system_index_lease_expires_at > func.clock_timestamp(),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if space is None:
            raise SourceLeaseLost("System indexing publication no longer owns its claim")
        return space

    async def close(self) -> None:
        """Release only this stopped owner, including an expired one; never its successor."""
        async with get_db_context() as db:
            await db.execute(
                update(RAGSpace)
                .where(
                    RAGSpace.id == self.space_id,
                    RAGSpace.is_system.is_(True),
                    RAGSpace.embedding_rebuild["id"].astext == str(self.rebuild.id),
                )
                .values(embedding_rebuild=None, system_index_lease_expires_at=None)
            )
