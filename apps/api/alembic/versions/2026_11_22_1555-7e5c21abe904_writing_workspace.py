"""Persist the private writing workspace.

Revision ID: 7e5c21abe904
Revises: b25e4f6a0d93
Create Date: 2026-11-22
"""

import sqlalchemy as sa
from alembic import op

revision = "7e5c21abe904"
down_revision = "b25e4f6a0d93"
branch_labels = None
depends_on = None


def _identity() -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    """Create owner records and an append-only history addressable by revision number."""
    op.create_table(
        "writing_documents",
        *_identity(),
        sa.Column(
            "user_id", sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("format", sa.String(4), nullable=False),
        sa.Column("title_encrypted", sa.Text, nullable=False),
        sa.Column("revision", sa.BigInteger, nullable=False),
        sa.Column("stored_bytes", sa.BigInteger, nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("has_original", sa.Boolean, nullable=False),
        sa.Column("original_encrypted", sa.Text),
        sa.CheckConstraint("format IN ('txt', 'md', 'docx')", name="ck_writing_documents_format"),
        sa.CheckConstraint("revision > 0 AND stored_bytes > 0", name="ck_writing_documents_head"),
        sa.CheckConstraint(
            "has_original = (original_encrypted IS NOT NULL)", name="ck_writing_original"
        ),
    )
    op.create_index(
        "ix_writing_documents_owner_activity",
        "writing_documents",
        ["user_id", "archived_at", "updated_at", "id"],
    )
    op.create_table(
        "writing_revisions",
        *_identity(),
        sa.Column(
            "document_id",
            sa.Uuid,
            sa.ForeignKey("writing_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("number", sa.BigInteger, nullable=False),
        sa.Column("content_encrypted", sa.Text, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("archived", sa.Boolean, nullable=False),
        sa.Column("restored_from", sa.BigInteger),
        sa.CheckConstraint("number > 0", name="ck_writing_revisions_number"),
    )
    op.create_index(
        "uq_writing_revision_number", "writing_revisions", ["document_id", "number"], unique=True
    )
    op.create_table(
        "writing_receipts",
        *_identity(),
        sa.Column(
            "user_id", sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("command_id", sa.Uuid, nullable=False),
        sa.Column("document_id", sa.Uuid, nullable=False),
        sa.Column("revision", sa.BigInteger, nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "uq_writing_receipt_command", "writing_receipts", ["user_id", "command_id"], unique=True
    )
    op.create_index("ix_writing_receipt_expiry", "writing_receipts", ["user_id", "expires_at"])

    op.create_table(
        "writing_proposals",
        *_identity(),
        sa.Column(
            "document_id",
            sa.Uuid,
            sa.ForeignKey("writing_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.BigInteger, nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("applied_revision", sa.BigInteger),
        sa.Column("payload_encrypted", sa.Text, nullable=False),
        sa.CheckConstraint(
            "state IN ('pending', 'accepted', 'rejected')", name="ck_writing_proposal_state"
        ),
        sa.CheckConstraint(
            "(state = 'accepted') = (applied_revision IS NOT NULL)",
            name="ck_writing_proposal_applied",
        ),
    )
    op.create_index(
        "ix_writing_proposals_document_created",
        "writing_proposals",
        ["document_id", "created_at", "id"],
    )

    op.create_table(
        "writing_assist_jobs",
        *_identity(),
        sa.Column(
            "user_id", sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "document_id", sa.Uuid, sa.ForeignKey("writing_documents.id", ondelete="SET NULL")
        ),
        sa.Column("command_id", sa.Uuid, nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("cost_micros", sa.BigInteger, nullable=False),
        sa.Column("error_code", sa.String(48)),
        sa.CheckConstraint(
            "state IN ('running', 'ready', 'failed', 'cancelled', 'unknown')",
            name="ck_writing_assist_state",
        ),
        sa.CheckConstraint("cost_micros >= 0", name="ck_writing_assist_cost"),
    )
    op.create_index(
        "uq_writing_assist_owner_command",
        "writing_assist_jobs",
        ["user_id", "command_id"],
        unique=True,
    )
    op.create_index("ix_writing_assist_jobs_created_at", "writing_assist_jobs", ["created_at"])
    op.create_index("ix_writing_assist_jobs_document_id", "writing_assist_jobs", ["document_id"])

    op.create_table(
        "writing_exports",
        *_identity(),
        sa.Column(
            "user_id", sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "document_id", sa.Uuid, sa.ForeignKey("writing_documents.id", ondelete="SET NULL")
        ),
        sa.Column("revision", sa.BigInteger, nullable=False),
        sa.Column("command_id", sa.Uuid, nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("destination", sa.String(12), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("remote_id", sa.String(512)),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('running','saved','failed','unknown')", name="ck_writing_export_state"
        ),
        sa.CheckConstraint(
            "destination IN ('knowledge','drive')", name="ck_writing_export_destination"
        ),
    )
    op.create_index(
        "uq_writing_export_owner_command", "writing_exports", ["user_id", "command_id"], unique=True
    )
    op.create_index("ix_writing_exports_document_id", "writing_exports", ["document_id"])


def downgrade() -> None:
    """Remove the private workspace schema in dependency order."""
    op.drop_table("writing_exports")
    op.drop_table("writing_assist_jobs")
    op.drop_table("writing_proposals")
    op.drop_table("writing_receipts")
    op.drop_table("writing_revisions")
    op.drop_table("writing_documents")
