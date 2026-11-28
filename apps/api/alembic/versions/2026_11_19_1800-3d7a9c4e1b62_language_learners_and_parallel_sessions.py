"""Learner profiles, and one open session per practised language beside the Theatre's.

Revision ID: 3d7a9c4e1b62
Revises: f1c93a07bd52
Create Date: 2026-11-19 18:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "3d7a9c4e1b62"
down_revision: str = "f1c93a07bd52"
branch_labels: str | None = None
depends_on: str | None = None

_LANGUAGES = "('fr', 'en', 'es', 'de', 'it', 'zh-CN')"
_OPEN = "phase IN ('practising','paused')"


def upgrade() -> None:
    """Separate the Theatre's open session from one open session per practised language."""
    op.add_column("training_attempts", sa.Column("practice_language", sa.String(8)))
    # A prototype session read its language from its encrypted profile; a creation
    # now records it in clear, content-free, so the open-session rule can see it.
    op.create_check_constraint(
        "ck_training_practice_language",
        "training_attempts",
        "feature = 'language' OR practice_language IS NULL",
    )
    op.drop_index("uq_training_practising_owner", table_name="training_attempts")
    op.create_index(
        "uq_training_practising_theatre",
        "training_attempts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text(f"feature = 'theatre' AND {_OPEN}"),
    )
    op.create_index(
        "uq_training_practising_language",
        "training_attempts",
        ["user_id", "practice_language"],
        unique=True,
        postgresql_where=sa.text(f"feature = 'language' AND {_OPEN}"),
    )
    op.add_column("training_command_receipts", sa.Column("feature", sa.String(32)))
    op.execute(
        "UPDATE training_command_receipts AS receipt SET feature = attempt.feature "
        "FROM training_attempts AS attempt "
        "WHERE receipt.operation = 'create' AND attempt.id = receipt.resource_id"
    )
    op.create_table(
        "language_learners",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("level", sa.String(2), nullable=False),
        sa.Column("explanation_language", sa.String(8), nullable=False),
        sa.Column("variant", sa.String(8), nullable=False),
        sa.Column("goals_encrypted", sa.Text()),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("practised_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "language", name="uq_language_learner_language"),
        sa.CheckConstraint(f"language IN {_LANGUAGES}", name="ck_language_learner_language"),
        sa.CheckConstraint(
            f"explanation_language IN {_LANGUAGES}", name="ck_language_learner_explanation"
        ),
        sa.CheckConstraint(
            "level IN ('A1', 'A2', 'B1', 'B2', 'C1', 'C2')", name="ck_language_learner_level"
        ),
        sa.CheckConstraint("revision > 0", name="ck_language_learner_revision"),
    )
    op.create_index("ix_language_learners_user_id", "language_learners", ["user_id"])


def downgrade() -> None:
    """Refuse while an account holds two open sessions the former rule cannot hold."""
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM training_attempts WHERE "
            f"{_OPEN} GROUP BY user_id HAVING count(*) > 1)"
        )
    ):
        raise RuntimeError("parallel_training_sessions_require_closing_before_downgrade")
    op.drop_index("ix_language_learners_user_id", table_name="language_learners")
    op.drop_table("language_learners")
    op.drop_column("training_command_receipts", "feature")
    op.drop_index("uq_training_practising_language", table_name="training_attempts")
    op.drop_index("uq_training_practising_theatre", table_name="training_attempts")
    op.create_index(
        "uq_training_practising_owner",
        "training_attempts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text(_OPEN),
    )
    op.drop_constraint("ck_training_practice_language", "training_attempts", type_="check")
    op.drop_column("training_attempts", "practice_language")
