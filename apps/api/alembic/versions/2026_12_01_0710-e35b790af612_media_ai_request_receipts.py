"""Keep paid Media gesture ownership after cache expiry, reset and capability withdrawal.

Revision ID: e35b790af612
Revises: d2a68c490ef1
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e35b790af612"
down_revision: str | None = "d2a68c490ef1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Install the durable authority before enabling any worker with the new protocol."""
    op.create_table(
        "media_ai_requests",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("owner_token", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.String(128), nullable=False),
        sa.Column("feature", sa.String(16), nullable=False),
        sa.Column("request_digest", sa.Text(), nullable=False),
        sa.Column("config_digest", sa.Text(), nullable=False),
        sa.Column("facts_digest", sa.Text()),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("cost_known", sa.Boolean(), nullable=False),
        sa.Column("usage", postgresql.JSONB(none_as_null=True)),
        sa.Column("response_origin", sa.String(16)),
        sa.Column("error_code", sa.String(64)),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_token"),
        sa.UniqueConstraint("run_id"),
        sa.UniqueConstraint("user_id", "request_id", name="uq_media_ai_request_gesture"),
        sa.CheckConstraint(
            "state IN ('admitted','succeeded','failed','unknown')", name="ck_media_ai_request_state"
        ),
        sa.CheckConstraint(
            "feature IN ('tonight','search','why','translate')", name="ck_media_ai_request_feature"
        ),
        sa.CheckConstraint(
            "response_origin IN ('generated','held','no_model')", name="ck_media_ai_request_origin"
        ),
    )
    op.create_index("ix_media_ai_requests_user_id", "media_ai_requests", ["user_id"])


def downgrade() -> None:
    """Refuse to erase replay protection while any receipt exists."""
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM media_ai_requests)")):
        raise RuntimeError(
            "Media AI receipts exist; preserve their authority before a controlled rollback"
        )
    op.drop_index("ix_media_ai_requests_user_id", table_name="media_ai_requests")
    op.drop_table("media_ai_requests")
