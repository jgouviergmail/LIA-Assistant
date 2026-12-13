"""Operations runs are kept, and the CLI's credential is set from the application (ADR-408).

An administrator's task on a host used to exist only in the turn that launched it: three
confirmed tasks ran in production and their answers reached nobody (2026-12-06), and an
action that restarted LIA could not report at all.

``devops_runs`` records a run BEFORE the host is asked to start it and settles it from the
host's own verdict. What was asked and what came back are encrypted; codes, counts and
durations stay readable. ``follower_boot_id`` + ``liveness_attested`` let a run whose
follower died be taken over once PostgreSQL attests that boot is gone (ADR-378), never on
an age. No column holds what a run spent: the CLI runs on the administrator's own Claude
credential, whose cost and usage window the platform never records.

``devops_credentials`` holds what the Claude CLI authenticates with — one row at most,
encrypted, set by an administrator. The environment variable stays the fallback.

The downgrade drops both tables: the journal of past runs and the stored credential go
with them (the environment's credential, if any, is used again).

Revision ID: a3d9f6c2e815
Revises: c4a8e1f0b7d2
Create Date: 2026-12-08 04:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a3d9f6c2e815"
down_revision: str | None = "c4a8e1f0b7d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORIGIN_ID_COMMENT = (
    "The discussion the act was begun in; its return comes back there while the "
    "generation lives (ADR-378). NULL: begun outside any discussion, or before 2026-11-14."
)
_LIVENESS_COMMENT = (
    "PostgreSQL attested, in the transaction that created this claim, that its worker "
    "boot held its liveness lock: only such a claim is freed without an operator once "
    "that lock is free (ADR-378 amendment 2026-12-04)."
)


def upgrade() -> None:
    """Create the runs' journal and the credential's one row."""
    op.create_table(
        "devops_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="The administrator who asked.",
        ),
        sa.Column(
            "origin_conversation_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment=_ORIGIN_ID_COMMENT,
        ),
        sa.Column(
            "origin_conversation_revision",
            sa.BigInteger(),
            nullable=True,
            comment="The generation of that discussion when the act was begun.",
        ),
        sa.Column("server", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "error_code",
            sa.String(length=32),
            nullable=True,
            comment="Why it failed: the host's code, or the transport's. Never text.",
        ),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="The CLI session, which a later run may resume.",
        ),
        sa.Column("task_encrypted", sa.Text(), nullable=True),
        sa.Column(
            "result_encrypted",
            sa.Text(),
            nullable=True,
            comment="The verdict's content: report, commands, refusals. Fernet, JSON inside.",
        ),
        sa.Column("commands_count", sa.Integer(), nullable=False),
        sa.Column("denied_count", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("cli_version", sa.String(length=32), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column(
            "follower_boot_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="The worker boot following the run on the host; NULL once handed over.",
        ),
        sa.Column(
            "liveness_attested",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
            comment=_LIVENESS_COMMENT,
        ),
        sa.Column(
            "claim_token",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment=(
                "The follower's token: a settle or a release holds only while it is unchanged."
            ),
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "delivered_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the run's outcome reached the person: in its turn, or afterwards.",
        ),
        sa.CheckConstraint("kind IN ('inspect', 'act', 'selftest')", name="ck_devops_runs_kind"),
        sa.CheckConstraint(
            "status IN ('starting', 'running', 'succeeded', 'failed', 'lost')",
            name="ck_devops_runs_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["origin_conversation_id"], ["conversations.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_devops_runs_origin_conversation_id"),
        "devops_runs",
        ["origin_conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_devops_runs_user_created", "devops_runs", ["user_id", "created_at"], unique=False
    )
    op.create_index(
        "ix_devops_runs_unsettled",
        "devops_runs",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('starting', 'running')"),
    )
    op.create_index(
        "ix_devops_runs_untold",
        "devops_runs",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("delivered_at IS NULL"),
    )
    op.create_table(
        "devops_credentials",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("value_encrypted", sa.Text(), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "id = '00000000-0000-0000-0000-000000000000'::uuid",
            name="ck_devops_credentials_singleton",
        ),
        sa.CheckConstraint("kind IN ('oauth_token', 'api_key')", name="ck_devops_credentials_kind"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Drop the journal of past runs and the stored credential."""
    op.drop_table("devops_credentials")
    op.drop_index("ix_devops_runs_untold", table_name="devops_runs")
    op.drop_index("ix_devops_runs_unsettled", table_name="devops_runs")
    op.drop_index("ix_devops_runs_user_created", table_name="devops_runs")
    op.drop_index(op.f("ix_devops_runs_origin_conversation_id"), table_name="devops_runs")
    op.drop_table("devops_runs")
