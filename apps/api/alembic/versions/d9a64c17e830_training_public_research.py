"""Admit separately owned research steps without changing existing execution records."""

from alembic import op
import sqlalchemy as sa

revision: str = "d9a64c17e830"
down_revision: str | None = "b7d04e92a316"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Extend the purpose vocabulary; historical bills remain unchanged."""
    op.drop_constraint("ck_training_execution_purpose", "training_executions", type_="check")
    op.create_check_constraint(
        "ck_training_execution_purpose",
        "training_executions",
        "purpose IN ('actor','feedback','research_before','research_during')",
    )


def downgrade() -> None:
    """Refuse to discard or relabel research history for an older application."""
    if op.get_bind().scalar(
        sa.text(
            "SELECT count(*) FROM training_executions WHERE purpose IN ('research_before','research_during')"
        )
    ):
        raise RuntimeError("Research execution history requires this schema")
    op.drop_constraint("ck_training_execution_purpose", "training_executions", type_="check")
    op.create_check_constraint(
        "ck_training_execution_purpose", "training_executions", "purpose IN ('actor','feedback')"
    )
