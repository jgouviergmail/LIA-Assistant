"""A passage keeps its words: the lexical road of retrieval moves into the database.

Revision ID: 83b4d093f81b
Revises: d8f3d6a7cb97
Create Date: 2026-12-21 04:45:00.000000

Until this revision every API worker rebuilt an in-memory BM25 index of a whole space
before scoring a question, after every published document and at every worker start:
measured in production on 2026-12-18, 43 builds for 58 reuses in seven days, and 41 % of
the searches past five seconds (ADR-242 amendment 2026-12-21). The passage now carries the
words the application's tokenizer reads in it (``rag_spaces/lexical_terms.py``), and the
road counts and scores them in SQL, in the snapshot of the semantic search.

The column is written by the write door (``RAGChunkRepository.bulk_create_chunks``) and,
for the passages stored before it existed, by the maintenance tick
(``rag_spaces/lexical_fill.py``) -- NEVER here: ``alembic/env.py`` runs every pending
migration in ONE transaction, so an UPDATE of every passage would hold this table's
exclusive lock for minutes inside the container's 180-second start budget, and an
interrupted start would roll the whole deployment back. A NULL is « not yet written »,
read as « no lexical match », never as an error; the partial index is what the fill reads.

Adding a nullable column without a default rewrites nothing. Both indexes are built over
a column that is NULL on every row, in the deployment's stopped-writer window.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "83b4d093f81b"
down_revision: str | None = "d8f3d6a7cb97"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the words column and the two indexes the lexical road and the fill read."""
    op.execute("SET LOCAL max_parallel_maintenance_workers = 0")
    op.add_column(
        "rag_chunks",
        sa.Column(
            "lexemes",
            postgresql.TSVECTOR(),
            nullable=True,
            comment="Words of the passage for the lexical road, from the application's tokenizer",
        ),
    )
    op.create_index(
        "ix_rag_chunks_lexemes", "rag_chunks", ["lexemes"], postgresql_using="gin"
    )
    op.create_index(
        "ix_rag_chunks_lexemes_pending",
        "rag_chunks",
        ["id"],
        postgresql_where=sa.text("lexemes IS NULL"),
    )


def downgrade() -> None:
    """Remove the two indexes and the column; the vectors and texts are untouched."""
    op.drop_index("ix_rag_chunks_lexemes_pending", table_name="rag_chunks")
    op.drop_index("ix_rag_chunks_lexemes", table_name="rag_chunks")
    op.drop_column("rag_chunks", "lexemes")
