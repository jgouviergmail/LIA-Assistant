"""Keep serving vectors across dimensionality changes and fence each rebuild attempt.

Revision ID: e92b1c3d7a60
Revises: d81f0a2796e3
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "e92b1c3d7a60"
down_revision: str | None = "d81f0a2796e3"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Remove only the type modifier; retain every full precision vector and passage."""
    dimensions = list(
        op.get_bind()
        .execute(sa.text("SELECT DISTINCT vector_dims(embedding) FROM rag_chunks"))
        .scalars()
    )
    op.execute("DROP INDEX IF EXISTS ix_rag_chunks_embedding")
    op.execute("ALTER TABLE rag_chunks ALTER COLUMN embedding TYPE vector")
    op.alter_column(
        "rag_spaces",
        "serving_embedding_model",
        comment=(
            "Legacy serving-model pin for an unfinished pre-migration rebuild. "
            "New rebuilds use embedding_rebuild; otherwise readers resolve the "
            "complete identities actually stored and filter every query to one identity."
        ),
    )
    op.add_column(
        "rag_spaces",
        sa.Column(
            "embedding_rebuild",
            JSONB(none_as_null=True),
            nullable=True,
            comment="Durable rebuild attempt, complete target and still-serving generation identities",
        ),
    )
    op.add_column(
        "rag_documents",
        sa.Column(
            "embedding_rebuild_id",
            sa.Uuid(),
            nullable=True,
            comment="Exact space rebuild attempt completed by the published vectors",
        ),
    )
    # A parallel HNSW build reserves maintenance_work_mem in /dev/shm even
    # when the partial index is empty. Docker's default 64 MiB can be smaller
    # than that reservation. Keep this migration's builds in the leader only;
    # SET LOCAL leaves the operator's server/session configuration unchanged.
    op.execute("SET LOCAL max_parallel_maintenance_workers = 0")
    for dimension in sorted(set(dimensions) | {768, 1536}):
        if type(dimension) is not int or not 1 <= dimension <= 16000:
            raise RuntimeError("Invalid persisted vector dimension")
        if dimension <= 2000:
            op.execute(
                f"CREATE INDEX ix_rag_chunks_embedding_{dimension} ON rag_chunks "
                f"USING hnsw ((embedding::vector({dimension})) vector_cosine_ops) "
                f"WHERE vector_dims(embedding) = {dimension}"
            )


def downgrade() -> None:
    """Refuse to erase an unfinished rebuild or coerce vectors from different dimensions."""
    bind = op.get_bind()
    if bind.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM rag_spaces WHERE embedding_rebuild IS NOT NULL)")
    ):
        raise RuntimeError("Finish RAG generation rebuilds before downgrade")
    dimensions = list(
        bind.execute(sa.text("SELECT DISTINCT vector_dims(embedding) FROM rag_chunks")).scalars()
    )
    if len(dimensions) > 1:
        raise RuntimeError("Mixed RAG dimensions cannot be downgraded without data loss")
    dimension = dimensions[0] if dimensions else 1536
    if type(dimension) is not int or not 1 <= dimension <= 2000:
        raise RuntimeError("RAG dimensions exceed the previous full precision index limit")
    indexes = list(
        bind.execute(
            sa.text(
                "SELECT indexname FROM pg_indexes WHERE schemaname = current_schema() "
                "AND tablename = 'rag_chunks' AND indexname ~ '^ix_rag_chunks_embedding_[0-9]+$'"
            )
        ).scalars()
    )
    for index in indexes:
        op.execute(sa.text(f'DROP INDEX "{index}"'))
    op.execute(f"ALTER TABLE rag_chunks ALTER COLUMN embedding TYPE vector({dimension})")
    op.execute("SET LOCAL max_parallel_maintenance_workers = 0")
    op.execute(
        "CREATE INDEX ix_rag_chunks_embedding ON rag_chunks USING hnsw (embedding vector_cosine_ops)"
    )
    op.drop_column("rag_documents", "embedding_rebuild_id")
    op.drop_column("rag_spaces", "embedding_rebuild")
    op.alter_column(
        "rag_spaces",
        "serving_embedding_model",
        comment=(
            "Generational RAG continuity (AC-001): the embedding-model generation "
            "that retrieval must embed queries with AND filter chunks to for this "
            "space. NULL = single generation, serve every chunk (steady state). "
            "During a same-dimension reindex it is pinned to the OLD model so the "
            "stable generation stays fully readable while the NEW generation is "
            "built side by side, then flipped atomically per space."
        ),
    )
