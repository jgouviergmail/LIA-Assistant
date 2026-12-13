"""The person's vault: the logins they keep for LIA to sign in with (ADR-419).

Revision ID: a6d2f8c41e7b
Revises: f3c8a1d6b9e2
Create Date: 2026-12-11 06:00:00.000000

``vault_logins`` keeps one login per (account, site): the site in clear (an https host,
lowercase, ASCII, without www), the identifier and the password SEALED by the vault's own
authenticated encryption (``domains/vault/crypto``), each seal bound to the account, the
login and the field. The account's deletion purges the rows; a reset keeps them.

The downgrade drops the table and with it every kept login: the former code has no vault.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a6d2f8c41e7b"
down_revision: str | None = "f3c8a1d6b9e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM column carries the same bound.
_SITE_MAX_CHARS = 260


def upgrade() -> None:
    """Create the logins table and its one-login-per-site index."""
    op.create_table(
        "vault_logins",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            comment="The account that kept it; purged with the account.",
        ),
        sa.Column(
            "site",
            sa.String(_SITE_MAX_CHARS),
            nullable=False,
            comment="The https host it belongs to: lowercase, ASCII, without www (vault/sites).",
        ),
        sa.Column(
            "username_sealed",
            sa.Text(),
            nullable=False,
            comment="The identifier, sealed to the account, the login and the field (vault/crypto).",
        ),
        sa.Column(
            "password_sealed",
            sa.Text(),
            nullable=False,
            comment="The password, sealed likewise; never returned, only replaced.",
        ),
    )
    op.create_index("uq_vault_logins_site", "vault_logins", ["user_id", "site"], unique=True)


def downgrade() -> None:
    """Drop the table: the former code keeps no login."""
    op.drop_index("uq_vault_logins_site", table_name="vault_logins")
    op.drop_table("vault_logins")
