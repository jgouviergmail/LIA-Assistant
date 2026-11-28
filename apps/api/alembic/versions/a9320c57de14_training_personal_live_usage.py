"""Retain indicative personal-key Live observations independently of platform billing."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "a9320c57de14"
down_revision: str | None = "f5b812d0a967"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Create content-free per-connection figures; historical unknown costs stay unknown."""
    op.create_table(
        "training_live_usage",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attempt_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("generation", sa.BigInteger(), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(256), nullable=False),
        sa.Column("usd_eur_rate", sa.Numeric(20, 10), nullable=False),
        sa.Column("rates", postgresql.JSONB(none_as_null=True)),
        sa.Column("observation", postgresql.JSONB(none_as_null=True)),
        sa.Column("vendor_bill", postgresql.JSONB(none_as_null=True)),
        sa.Column("provider_conversation_id", sa.String(128)),
        sa.Column("tokens", sa.BigInteger()),
        sa.Column("cost_eur", sa.Numeric(20, 10)),
        sa.Column("seconds", sa.Float(), nullable=False),
        sa.Column("finalized", sa.Boolean(), nullable=False),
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
    )
    op.create_index("ix_training_live_usage_user_id", "training_live_usage", ["user_id"])
    op.create_index("ix_training_live_usage_attempt_id", "training_live_usage", ["attempt_id"])
    op.create_index(
        "uq_training_live_vendor_conversation",
        "training_live_usage",
        ["user_id", "provider", "provider_conversation_id"],
        unique=True,
    )


def downgrade() -> None:
    """Refuse to discard observed personal figures without an explicit data decision."""
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM training_live_usage)")):
        raise RuntimeError("Personal Live observations must be exported before downgrade")
    op.drop_table("training_live_usage")
