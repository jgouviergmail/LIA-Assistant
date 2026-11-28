"""Admit explicit private language help while preserving retained Theatre records."""

import sqlalchemy as sa
from alembic import op

revision: str = "f1c93a07bd52"
down_revision: str = "c5a8e2f71d34"
branch_labels: str | None = None
depends_on: str | None = None


def _purposes(values: str) -> None:
    op.drop_constraint("ck_training_execution_purpose", "training_executions", type_="check")
    op.create_check_constraint(
        "ck_training_execution_purpose", "training_executions", f"purpose IN ({values})"
    )


def upgrade() -> None:
    """Existing feature strings use native VARCHAR and encrypted versioned content."""
    _purposes("'actor','help','feedback','research_before','research_during'")


def downgrade() -> None:
    """Refuse to leave a previous application unable to read private language records."""
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM training_attempts WHERE feature='language' "
            "UNION ALL SELECT 1 FROM training_executions WHERE feature='language' "
            "UNION ALL SELECT 1 FROM training_saved_outcomes WHERE feature='language')"
        )
    ):
        raise RuntimeError("language_records_require_export_and_erasure_before_downgrade")
    _purposes("'actor','feedback','research_before','research_during'")
