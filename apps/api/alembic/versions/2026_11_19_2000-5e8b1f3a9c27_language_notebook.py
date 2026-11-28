"""The language notebook: entries with their review schedule, the review log, session metrics.

Revision ID: 5e8b1f3a9c27
Revises: 3d7a9c4e1b62
Create Date: 2026-11-19 20:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "5e8b1f3a9c27"
down_revision: str = "3d7a9c4e1b62"
branch_labels: str | None = None
depends_on: str | None = None

_LANGUAGES = "('fr', 'en', 'es', 'de', 'it', 'zh-CN')"


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def _owner() -> sa.Column:
    return sa.Column(
        "user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )


def upgrade() -> None:
    """Create the notebook, its review log and the content-free session summaries."""
    op.create_table(
        "language_notebook_entries",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, nullable=False),
        _owner(),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("content_encrypted", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column(
            "source_attempt_id",
            UUID(as_uuid=True),
            sa.ForeignKey("training_attempts.id", ondelete="SET NULL"),
        ),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("step", sa.SmallInteger()),
        sa.Column("stability", sa.Float()),
        sa.Column("difficulty", sa.Float()),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_review_at", sa.DateTime(timezone=True)),
        sa.Column("reps", sa.Integer(), nullable=False),
        sa.Column("lapses", sa.Integer(), nullable=False),
        sa.Column("known", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("user_id", "language", "fingerprint", name="uq_language_notebook_term"),
        sa.CheckConstraint(f"language IN {_LANGUAGES}", name="ck_language_notebook_language"),
        sa.CheckConstraint(
            "kind IN ('word', 'expression', 'grammar', 'culture')", name="ck_language_notebook_kind"
        ),
        sa.CheckConstraint(
            "origin IN ('debrief', 'card', 'drill', 'manual')", name="ck_language_notebook_origin"
        ),
        sa.CheckConstraint(
            "state IN ('learning', 'review', 'relearning')", name="ck_language_notebook_state"
        ),
        sa.CheckConstraint(
            "reps >= 0 AND lapses >= 0 AND revision > 0", name="ck_language_notebook_counts"
        ),
    )
    op.create_index(
        "ix_language_notebook_entries_user_id", "language_notebook_entries", ["user_id"]
    )
    op.create_index(
        "ix_language_notebook_due", "language_notebook_entries", ["user_id", "language", "due_at"]
    )
    op.create_index(
        "ix_language_notebook_listing",
        "language_notebook_entries",
        ["user_id", "language", "created_at", "id"],
    )
    op.create_table(
        "language_review_log",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, nullable=False),
        _owner(),
        sa.Column(
            "entry_id",
            UUID(as_uuid=True),
            sa.ForeignKey("language_notebook_entries.id", ondelete="SET NULL"),
        ),
        sa.Column("command_id", UUID(as_uuid=True), nullable=False),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("first_review", sa.Boolean(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("user_id", "command_id", name="uq_language_review_command"),
        sa.CheckConstraint("rating BETWEEN 1 AND 4", name="ck_language_review_rating"),
        sa.CheckConstraint(
            "mode IN ('flashcard', 'typing', 'cloze', 'choice', 'context', 'drill')",
            name="ck_language_review_mode",
        ),
        sa.CheckConstraint(f"language IN {_LANGUAGES}", name="ck_language_review_language"),
    )
    op.create_index("ix_language_review_log_user_id", "language_review_log", ["user_id"])
    op.create_index("ix_language_review_log_entry_id", "language_review_log", ["entry_id"])
    op.create_index(
        "ix_language_review_history", "language_review_log", ["user_id", "language", "reviewed_at"]
    )
    op.create_table(
        "language_session_metrics",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "attempt_id",
            UUID(as_uuid=True),
            sa.ForeignKey("training_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        _owner(),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("level", sa.String(2), nullable=False),
        sa.Column("activity", sa.String(16), nullable=False),
        sa.Column("situation", sa.String(48)),
        sa.Column("modality", sa.String(16), nullable=False),
        sa.Column("objectives_met", sa.SmallInteger(), nullable=False),
        sa.Column("objectives_total", sa.SmallInteger(), nullable=False),
        sa.Column("corrections", JSONB(), nullable=False),
        sa.Column("entries_added", sa.SmallInteger(), nullable=False),
        sa.Column("challenge", sa.String(16)),
        *_timestamps(),
        sa.UniqueConstraint("attempt_id", name="uq_language_metrics_attempt"),
        sa.CheckConstraint(f"language IN {_LANGUAGES}", name="ck_language_metrics_language"),
        sa.CheckConstraint(
            "level IN ('A1', 'A2', 'B1', 'B2', 'C1', 'C2')", name="ck_language_metrics_level"
        ),
        sa.CheckConstraint(
            "challenge IS NULL OR challenge IN ('too_easy', 'right', 'too_hard')",
            name="ck_language_metrics_challenge",
        ),
        sa.CheckConstraint(
            "objectives_met >= 0 AND objectives_met <= objectives_total AND entries_added >= 0",
            name="ck_language_metrics_counts",
        ),
    )
    op.create_index("ix_language_session_metrics_user_id", "language_session_metrics", ["user_id"])
    op.create_index(
        "ix_language_metrics_history",
        "language_session_metrics",
        ["user_id", "language", "created_at"],
    )


def downgrade() -> None:
    """Refuse while a notebook holds words: they would be lost, not moved."""
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM language_notebook_entries)")):
        raise RuntimeError("language_notebooks_require_export_and_erasure_before_downgrade")
    op.drop_table("language_session_metrics")
    op.drop_table("language_review_log")
    op.drop_table("language_notebook_entries")
