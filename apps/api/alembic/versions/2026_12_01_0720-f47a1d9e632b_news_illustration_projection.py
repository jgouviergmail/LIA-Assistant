"""Index News illustrations and retain explicit uncertain-work replacement provenance.

Older records deliberately remain unknown (NULL), so the authorized proxy may
resolve them. New writes carry an exact declaration. No picture or URL is copied.
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "f47a1d9e632b"
down_revision: str | None = "e35b790af612"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep old availability unknown and give future writes an explicit default."""
    for table in ("news_article_revisions", "news_saved_articles"):
        op.add_column(table, sa.Column("has_image", sa.Boolean(), nullable=True))
        op.alter_column(table, "has_image", server_default=sa.false())
    op.add_column("news_jobs", sa.Column("replaces_job_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_news_job_replacement",
        "news_jobs",
        "news_jobs",
        ["replaces_job_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Remove only the disposable projection; encrypted source evidence remains intact."""
    op.drop_constraint("fk_news_job_replacement", "news_jobs", type_="foreignkey")
    op.drop_column("news_jobs", "replaces_job_id")
    for table in ("news_saved_articles", "news_article_revisions"):
        op.drop_column(table, "has_image")
