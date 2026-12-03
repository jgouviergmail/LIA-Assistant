"""Keep independent fair cursors for each optional News assistance.

Revision ID: b8d51f06a423
Revises: a6c40e93b217
"""

from alembic import op
import sqlalchemy as sa

revision: str = "b8d51f06a423"
down_revision: str | None = "a6c40e93b217"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Only scheduling cursors; no content, model call or setting is created."""
    op.add_column("news_jobs", sa.Column("evidence_key", sa.String(64), nullable=True))
    op.add_column("news_jobs", sa.Column("assist_language", sa.String(10), nullable=True))
    op.create_index(
        "ix_news_job_evidence", "news_jobs", ["user_id", "evidence_key", "created_at", "id"]
    )
    for name in ("last_digest_attempt_at", "last_topics_attempt_at", "last_grouping_attempt_at"):
        op.add_column(
            "news_preferences", sa.Column(name, sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    """Remove cursors while retaining preferences, articles and financial receipts."""
    op.drop_index("ix_news_job_evidence", table_name="news_jobs")
    op.drop_column("news_jobs", "evidence_key")
    op.drop_column("news_jobs", "assist_language")
    for name in ("last_grouping_attempt_at", "last_topics_attempt_at", "last_digest_attempt_at"):
        op.drop_column("news_preferences", name)
