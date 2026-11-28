"""SQL authority for lexical-cache identity, independent of space/document lock order."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.models import BaseModel


class RAGCorpusRevision(BaseModel):
    """One transactionally advanced cache revision per space, maintained by SQL triggers."""

    __tablename__ = "rag_corpus_revisions"

    id: Mapped[UUID] = mapped_column(
        ForeignKey("rag_spaces.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


async def read_corpus_revisions(db: AsyncSession, space_ids: list[UUID]) -> dict[UUID, int]:
    """Read all requested authorities in the caller's snapshot, refusing incomplete state.

    Args:
        db: Short-lived reader session, also used to read semantic candidates.
        space_ids: Already authorized spaces; this helper confers no access.

    Returns:
        Complete per-space revisions, including empty corpora.

    Raises:
        RuntimeError: A space has no revision authority; no cached result is safe.
    """
    if not space_ids:
        return {}
    rows = await db.execute(
        select(RAGCorpusRevision.id, RAGCorpusRevision.revision).where(
            RAGCorpusRevision.id.in_(space_ids)
        )
    )
    revisions = dict(rows.tuples().all())
    if set(revisions) != set(space_ids):
        raise RuntimeError("RAG corpus revision authority is incomplete")
    return revisions
