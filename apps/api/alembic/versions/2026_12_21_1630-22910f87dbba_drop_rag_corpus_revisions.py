"""The per-space corpus revisions leave with the in-memory lexical index they kept fresh.

Revision ID: 22910f87dbba
Revises: 83b4d093f81b
Create Date: 2026-12-21 16:30:00.000000

Revision ``b25e4f6a0d93`` (2026-11-21) gave every space a revision row that statement-level
triggers advanced on each passage write, so a worker could tell its in-memory BM25 index
was stale. Revision ``83b4d093f81b`` moved the lexical road into the database (ADR-242
amendment 2026-12-21): nothing reads the revisions any more, while every passage write
still paid the triggers' lock on a revision row. Both revisions ship in the same
deployment; this one drops the table, its two functions and its five triggers.

The downgrade puts them back as ``b25e4f6a0d93`` created them, every existing space seeded
at revision 0 under the same table locks: a code version reading them again starts from a
consistent authority. Its SQL is that revision's, verbatim (a migration never imports
another).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "22910f87dbba"
down_revision: str | None = "83b4d093f81b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHUNK_OPERATIONS = ("insert", "delete", "update", "truncate")


def upgrade() -> None:
    """Drop the triggers, then their functions, then the table they wrote."""
    op.execute("DROP TRIGGER rag_corpus_revision_space_insert ON rag_spaces")
    for operation in _CHUNK_OPERATIONS:
        op.execute(f"DROP TRIGGER rag_corpus_revision_{operation} ON rag_chunks")
    op.execute("DROP FUNCTION rag_corpus_revision_chunks()")
    op.execute("DROP FUNCTION rag_corpus_revision_space_insert()")
    op.drop_table("rag_corpus_revisions")


def downgrade() -> None:
    """Recreate the table, seed every space, then reinstall the functions and triggers."""
    op.create_table(
        "rag_corpus_revisions",
        sa.Column(
            "id", sa.Uuid(), sa.ForeignKey("rag_spaces.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("revision", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.execute("LOCK TABLE rag_spaces, rag_chunks IN SHARE ROW EXCLUSIVE MODE")
    op.execute("INSERT INTO rag_corpus_revisions (id) SELECT id FROM rag_spaces")
    op.execute("""
        CREATE OR REPLACE FUNCTION rag_corpus_revision_space_insert() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO rag_corpus_revisions (id, revision, created_at, updated_at)
            SELECT id, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP FROM new_spaces;
            RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION rag_corpus_revision_chunks() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE affected uuid[];
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT array_agg(DISTINCT space_id) INTO affected FROM new_chunks;
            ELSIF TG_OP = 'DELETE' THEN
                SELECT array_agg(DISTINCT space_id) INTO affected FROM old_chunks;
            ELSIF TG_OP = 'UPDATE' THEN
                SELECT array_agg(space_id) INTO affected FROM (
                    SELECT space_id FROM old_chunks UNION SELECT space_id FROM new_chunks
                ) spaces;
            ELSE
                SELECT array_agg(id) INTO affected FROM rag_corpus_revisions;
            END IF;
            PERFORM id FROM rag_corpus_revisions WHERE id = ANY(affected) ORDER BY id FOR UPDATE;
            UPDATE rag_corpus_revisions SET revision = revision + 1, updated_at = CURRENT_TIMESTAMP
            WHERE id = ANY(affected);
            RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER rag_corpus_revision_space_insert AFTER INSERT ON rag_spaces
        REFERENCING NEW TABLE AS new_spaces FOR EACH STATEMENT
        EXECUTE FUNCTION rag_corpus_revision_space_insert()
    """)
    for operation, transition in (
        ("INSERT", "NEW TABLE AS new_chunks"),
        ("DELETE", "OLD TABLE AS old_chunks"),
        ("UPDATE", "OLD TABLE AS old_chunks NEW TABLE AS new_chunks"),
    ):
        op.execute(
            f"CREATE TRIGGER rag_corpus_revision_{operation.lower()} AFTER {operation} ON rag_chunks "
            f"REFERENCING {transition} FOR EACH STATEMENT EXECUTE FUNCTION rag_corpus_revision_chunks()"
        )
    op.execute("""
        CREATE TRIGGER rag_corpus_revision_truncate AFTER TRUNCATE ON rag_chunks
        FOR EACH STATEMENT EXECUTE FUNCTION rag_corpus_revision_chunks()
    """)
