"""A grant may name a site: LIA signs in with a kept login without asking (ADR-419, A2).

Revision ID: c3f7a9e15b28
Revises: a6d2f8c41e7b
Create Date: 2026-12-11 09:20:00.000000

``act_authorizations.target_kind`` takes a fourth kind, ``site``: the act « sign in with your
vault » (``authority/acts.Act.SIGN_IN``) reaches the site whose login the person kept, an
https host as ``vault/sites.normalize_site`` writes it (at most 260 characters, within the
column's 320). The CHECK is replaced whole; no row changes on the way up.

The downgrade withdraws the grants that name a site before it restores the former CHECK: the
former code knows no sign-in act and could not read them.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3f7a9e15b28"
down_revision: str | None = "a6d2f8c41e7b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "act_authorizations"
_COLUMN = "target_kind"
_CHECK = "ck_act_authorizations_target_kind"
#: Frozen at this revision: the ORM declares the same lists and comments.
_KINDS_AFTER = "target_kind IN ('address', 'phone', 'own', 'site')"
_KINDS_BEFORE = "target_kind IN ('address', 'phone', 'own')"
_COMMENT_AFTER = "address | phone | own | site (authority/acts.TargetKind)."
_COMMENT_BEFORE = "address | phone | own."


def _comment(comment: str, existing: str) -> None:
    op.alter_column(
        _TABLE,
        _COLUMN,
        existing_type=sa.String(16),
        existing_nullable=False,
        comment=comment,
        existing_comment=existing,
    )


def upgrade() -> None:
    """Let a grant name a site."""
    op.drop_constraint(_CHECK, _TABLE, type_="check")
    op.create_check_constraint(_CHECK, _TABLE, _KINDS_AFTER)
    _comment(_COMMENT_AFTER, _COMMENT_BEFORE)


def downgrade() -> None:
    """Withdraw the grants that name a site, then restore the former kinds."""
    op.execute(f"DELETE FROM {_TABLE} WHERE target_kind = 'site'")
    op.drop_constraint(_CHECK, _TABLE, type_="check")
    op.create_check_constraint(_CHECK, _TABLE, _KINDS_BEFORE)
    _comment(_COMMENT_BEFORE, _COMMENT_AFTER)
