"""The person dispenses LIA from asking, per act and target: act authorizations (ADR-418).

Revision ID: b6e2d9a4c7f1
Revises: c7e4a19d5b30
Create Date: 2026-12-11 00:30:00.000000

``act_authorizations`` holds one row per grant: an act (« write by e-mail ») toward one
target (an address, a line, or the person's own space), granted from a
confirmation card or typed in the settings. Revoking stamps ``revoked_at`` and keeps the
row, so the register's reference stays readable; a partial unique index holds at most one
ACTIVE grant per (account, act, target). The account's deletion removes its grants.

The downgrade drops the table: the former code reads no grant, and every act asks again.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b6e2d9a4c7f1"
down_revision: str | None = "c7e4a19d5b30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM columns carry the same bounds.
_ACT_MAX_CHARS = 32
_TARGET_MAX_CHARS = 320


def upgrade() -> None:
    """Create the grants table, its active-grant index and its account index."""
    op.create_table(
        "act_authorizations",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            comment="The account that granted it; the grant leaves with the account.",
        ),
        sa.Column(
            "act",
            sa.String(_ACT_MAX_CHARS),
            nullable=False,
            comment="The act, as authority/acts.Act names it.",
        ),
        sa.Column(
            "target_kind",
            sa.String(16),
            nullable=False,
            comment="address | phone | own.",
        ),
        sa.Column(
            "target",
            sa.String(_TARGET_MAX_CHARS),
            nullable=False,
            comment="The normalised target a draft's reader yields (authority/acts).",
        ),
        sa.Column(
            "granted_from",
            sa.String(16),
            nullable=False,
            comment="card: from a confirmation card; settings: typed in the settings.",
        ),
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the person withdrew it; NULL while it holds.",
        ),
        sa.CheckConstraint(
            "target_kind IN ('address', 'phone', 'own')",
            name="ck_act_authorizations_target_kind",
        ),
        sa.CheckConstraint(
            "granted_from IN ('card', 'settings')",
            name="ck_act_authorizations_granted_from",
        ),
    )
    op.create_index(
        "uq_act_authorizations_active",
        "act_authorizations",
        ["user_id", "act", "target_kind", "target"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index("ix_act_authorizations_user_id", "act_authorizations", ["user_id"])


def downgrade() -> None:
    """Drop the grants: every act asks again."""
    op.drop_index("ix_act_authorizations_user_id", table_name="act_authorizations")
    op.drop_index("uq_act_authorizations_active", table_name="act_authorizations")
    op.drop_table("act_authorizations")
