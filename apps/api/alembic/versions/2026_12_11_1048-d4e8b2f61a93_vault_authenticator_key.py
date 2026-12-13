"""A kept login may hold its site's authenticator key, sealed (ADR-419, A3).

Revision ID: d4e8b2f61a93
Revises: c3f7a9e15b28
Create Date: 2026-12-11 10:48:00.000000

``vault_logins.authenticator_sealed`` holds the key a site shows when its second factor is
turned on, sealed by the vault's own cipher (``domains/vault/crypto``) under the field
``authenticator``, like the password; NULL when the person keeps none. No row changes on the
way up.

The downgrade drops the column and with it every kept key: the former code computes no code.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e8b2f61a93"
down_revision: str | None = "c3f7a9e15b28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Give a login room for its site's authenticator key."""
    op.add_column(
        "vault_logins",
        sa.Column(
            "authenticator_sealed",
            sa.Text(),
            nullable=True,
            comment="The site's authenticator key (A3), sealed likewise; NULL when none is kept.",
        ),
    )


def downgrade() -> None:
    """Drop the kept authenticator keys."""
    op.drop_column("vault_logins", "authenticator_sealed")
