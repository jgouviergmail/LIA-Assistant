"""Language engine: an accounted preparing call, and session summaries outlive their session.

A language session's situation card and exercise set are written by an accounted call
(purpose ``prepare``). A session summary holds no words: like a notebook entry, it stays
when its session is deleted or expires, so progress keeps its history.

Revision ID: 7c2d4e6f8a10
Revises: 5e8b1f3a9c27
Create Date: 2026-11-19 21:00:00
"""

import sqlalchemy as sa
from alembic import op

revision: str = "7c2d4e6f8a10"
down_revision: str = "5e8b1f3a9c27"
branch_labels: str | None = None
depends_on: str | None = None

_METRICS_ATTEMPT = "language_session_metrics_attempt_id_fkey"


def _purposes(values: str) -> None:
    op.drop_constraint("ck_training_execution_purpose", "training_executions", type_="check")
    op.create_check_constraint(
        "ck_training_execution_purpose", "training_executions", f"purpose IN ({values})"
    )


def _metrics_attempt(ondelete: str) -> None:
    op.drop_constraint(_METRICS_ATTEMPT, "language_session_metrics", type_="foreignkey")
    op.create_foreign_key(
        _METRICS_ATTEMPT,
        "language_session_metrics",
        "training_attempts",
        ["attempt_id"],
        ["id"],
        ondelete=ondelete,
    )


def upgrade() -> None:
    """Admit the preparing call; detach a summary from its session instead of erasing it."""
    _purposes("'actor','prepare','help','feedback','research_before','research_during'")
    op.alter_column("language_session_metrics", "attempt_id", nullable=True)
    _metrics_attempt("SET NULL")


def downgrade() -> None:
    """Refuse while a recorded preparation or a detached summary would break the former schema."""
    bind = op.get_bind()
    if bind.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM training_executions WHERE purpose = 'prepare')")
    ):
        raise RuntimeError("language_preparations_require_erasure_before_downgrade")
    if bind.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM language_session_metrics WHERE attempt_id IS NULL)")
    ):
        raise RuntimeError("language_detached_summaries_require_erasure_before_downgrade")
    _metrics_attempt("CASCADE")
    op.alter_column("language_session_metrics", "attempt_id", nullable=False)
    _purposes("'actor','help','feedback','research_before','research_during'")
