"""Keep native mail adoption identities apart from transient rehearsal previews."""

from datetime import datetime

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "f5b812d0a967"
down_revision: str | None = "e2f71c96a408"
branch_labels: str | None = None
depends_on: str | None = None


def _timestamps() -> list[sa.Column[datetime]]:
    """The two native UTC timestamps used by both related tables."""
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    """One opaque composition, one durable provider claim, separately erasable words."""
    op.create_table(
        "training_mail_handoffs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_kind", sa.String(16), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_revision", sa.BigInteger(), nullable=False),
        sa.Column("text_digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("claim_token", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("draft_id", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("source_kind IN ('attempt','saved')", name="ck_training_mail_source"),
        sa.CheckConstraint("source_revision > 0", name="ck_training_mail_revision"),
        sa.CheckConstraint("expires_at > created_at", name="ck_training_mail_lifetime"),
        sa.CheckConstraint(
            "state IN ('ready','running','saved','unknown')", name="ck_training_mail_state"
        ),
        sa.CheckConstraint(
            "state = 'ready' OR claim_token IS NOT NULL", name="ck_training_mail_claim"
        ),
        sa.CheckConstraint(
            "state <> 'saved' OR draft_id IS NOT NULL", name="ck_training_mail_saved"
        ),
    )
    op.create_index("ix_training_mail_handoffs_user_id", "training_mail_handoffs", ["user_id"])
    op.create_index(
        "ix_training_mail_source", "training_mail_handoffs", ["source_kind", "source_id"]
    )
    op.create_index("ix_training_mail_expiry", "training_mail_handoffs", ["expires_at", "id"])
    op.create_table(
        "training_mail_payloads",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("body_encrypted", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["id"], ["training_mail_handoffs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_training_mail_payloads_user_id", "training_mail_payloads", ["user_id"])


def downgrade() -> None:
    """A rollback cannot erase unresolved native provider submissions or selected words."""
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM training_mail_handoffs")):
        raise RuntimeError("Rehearsal mail compositions require this schema")
    op.drop_table("training_mail_payloads")
    op.drop_table("training_mail_handoffs")
