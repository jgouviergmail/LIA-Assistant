"""External access keys: a personal key for the person's own devices (spec 2026-11-29).

Revision ID: e1a7c3f9b2d4
Revises: b6e2d9a4c7f1
Create Date: 2026-12-11 04:00:00.000000

``external_access_grants`` holds one row per device the person authorized: its label (encrypted),
its level and its « concise answers » option. ``external_access_tokens`` holds the secrets that
open a grant, as SHA-256 hex digests only; a composite foreign key ``(user_id, grant_id)`` makes
a token of another account's grant impossible. Revoking stamps ``revoked_at`` and keeps the rows.
The account's deletion removes them.

``users.external_access_preferences`` carries the person's switch (unreadable reads as off), and
an index on ``conversation_executions (user_id, run_id)`` serves the status of a request.

The downgrade drops all four: the former code reads none of them, and no device can call.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e1a7c3f9b2d4"
down_revision: str | None = "b6e2d9a4c7f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the grants and tokens tables, the person's switch and the run index."""
    op.create_table(
        "external_access_grants",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            comment="The account that made the key; the key leaves with the account.",
        ),
        sa.Column("kind", sa.String(16), nullable=False, comment="personal_key."),
        sa.Column(
            "label_encrypted",
            sa.Text(),
            nullable=False,
            comment="The person's own words for the device, encrypted.",
        ),
        sa.Column("access_level", sa.String(16), nullable=False, comment="read | standard | full."),
        sa.Column(
            "concise_answers",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="Answers as short as their facts allow.",
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the key stopped; NULL while it holds.",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_external_access_grants_owner_id"),
        sa.CheckConstraint("kind IN ('personal_key')", name="ck_external_access_grants_kind"),
        sa.CheckConstraint(
            "access_level IN ('read','standard','full')",
            name="ck_external_access_grants_level",
        ),
    )
    op.create_index(
        "ix_external_access_grants_owner",
        "external_access_grants",
        ["user_id", "revoked_at"],
    )
    op.create_table(
        "external_access_tokens",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("grant_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, comment="personal."),
        sa.Column(
            "token_hash",
            sa.String(64),
            nullable=False,
            unique=True,
            comment="SHA-256 hex of the secret; the secret is never stored.",
        ),
        sa.Column(
            "token_prefix",
            sa.String(16),
            nullable=False,
            comment="The secret's first characters, shown in the list.",
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id", "grant_id"],
            ["external_access_grants.user_id", "external_access_grants.id"],
            ondelete="CASCADE",
            name="fk_external_access_tokens_grant",
        ),
        sa.CheckConstraint("kind IN ('personal')", name="ck_external_access_tokens_kind"),
    )
    op.create_index("ix_external_access_tokens_grant", "external_access_tokens", ["grant_id"])
    op.add_column(
        "users",
        sa.Column(
            "external_access_preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="The person's external-access switch; unreadable reads as off.",
        ),
    )
    op.create_index(
        "ix_conversation_executions_user_run",
        "conversation_executions",
        ["user_id", "run_id"],
    )


def downgrade() -> None:
    """Drop the run index, the person's switch and both tables."""
    op.drop_index("ix_conversation_executions_user_run", table_name="conversation_executions")
    op.drop_column("users", "external_access_preferences")
    op.drop_index("ix_external_access_tokens_grant", table_name="external_access_tokens")
    op.drop_table("external_access_tokens")
    op.drop_index("ix_external_access_grants_owner", table_name="external_access_grants")
    op.drop_table("external_access_grants")
