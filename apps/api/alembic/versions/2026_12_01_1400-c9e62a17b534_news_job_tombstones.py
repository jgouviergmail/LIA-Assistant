"""Allow wordless terminal News identities without erasing financial obligations.

Revision ID: c9e62a17b534
Revises: b8d51f06a423
"""

from alembic import op
import sqlalchemy as sa

revision: str = "c9e62a17b534"
down_revision: str | None = "b8d51f06a423"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Existing live plans retain their shape; only completed content can expire."""
    op.drop_constraint("ck_news_job_alias", "news_jobs", type_="check")
    op.create_check_constraint(
        "ck_news_job_alias",
        "news_jobs",
        "(canonical_id IS NULL AND state <> 'alias' AND (plan_encrypted IS NOT NULL OR "
        "(state IN ('succeeded', 'failed', 'cancelled', 'uncertain') AND results_encrypted IS NULL))) "
        "OR (canonical_id IS NOT NULL AND state = 'alias' AND plan_encrypted IS NULL)",
    )
    for suffix, outcome in (("feed", []), ("feed_outcome", ["state"])):
        op.create_index(
            f"ix_news_job_{suffix}",
            "news_jobs",
            ["user_id", "work_class", "assist_language", "operation", *outcome, "created_at", "id"],
            postgresql_where=sa.text("canonical_id IS NULL AND plan_encrypted IS NOT NULL"),
        )


def downgrade() -> None:
    """Refuse to invent erased words or delete unknown debt to satisfy the old shape."""
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM news_jobs WHERE canonical_id IS NULL AND plan_encrypted IS NULL)"
        )
    ):
        raise RuntimeError("news_job_tombstones_require_review_before_downgrade")
    op.drop_index("ix_news_job_feed_outcome", table_name="news_jobs")
    op.drop_index("ix_news_job_feed", table_name="news_jobs")
    op.drop_constraint("ck_news_job_alias", "news_jobs", type_="check")
    op.create_check_constraint(
        "ck_news_job_alias",
        "news_jobs",
        "(canonical_id IS NULL AND state <> 'alias' AND plan_encrypted IS NOT NULL) "
        "OR (canonical_id IS NOT NULL AND state = 'alias' AND plan_encrypted IS NULL)",
    )
