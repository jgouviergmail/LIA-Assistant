"""Invalidate lexical snapshots atomically with every passage mutation.

Revision ID: b25e4f6a0d93
Revises: a14d3e5f9c82
Create Date: 2026-11-21
"""

from alembic import op
import sqlalchemy as sa

revision = "b25e4f6a0d93"
down_revision = "a14d3e5f9c82"
branch_labels = None
depends_on = None


def install_triggers() -> None:
    """Install statement-level authority, also used by the native test-schema builder.

    A separate row avoids acquiring the parent space lock after a writer has
    already acquired document/chunk locks. Multi-space statements lock revision
    rows in UUID order. A cascade may already have removed a revision row;
    UPDATE alone never resurrects a deleted space or its revision.
    """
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


def upgrade() -> None:
    """Seed existing spaces without rewriting their passages or changing serving policy."""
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
    # Exclude concurrent passage writes until all current spaces and triggers
    # are in the same committed schema transition. No data is removed.
    op.execute("LOCK TABLE rag_spaces, rag_chunks IN SHARE ROW EXCLUSIVE MODE")
    op.execute("INSERT INTO rag_corpus_revisions (id) SELECT id FROM rag_spaces")
    install_triggers()


def downgrade() -> None:
    """Withdraw cache authority; callers must be stopped before reverting their schema."""
    op.execute("DROP TRIGGER rag_corpus_revision_space_insert ON rag_spaces")
    for operation in ("insert", "delete", "update", "truncate"):
        op.execute(f"DROP TRIGGER rag_corpus_revision_{operation} ON rag_chunks")
    op.execute("DROP FUNCTION rag_corpus_revision_chunks()")
    op.execute("DROP FUNCTION rag_corpus_revision_space_insert()")
    op.drop_table("rag_corpus_revisions")
