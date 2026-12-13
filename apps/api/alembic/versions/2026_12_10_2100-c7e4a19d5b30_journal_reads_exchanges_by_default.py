"""The journal's consolidation reads the exchange history by default (ADR-416 amendment).

Revision ID: c7e4a19d5b30
Revises: 0b9e504e2844
Create Date: 2026-12-10 21:00:00.000000

The consolidation steps back from what was said over the last days: it reads the
account's exchange history as one block (ADR-416 amendment 2026-12-10). The choice to
let it — ``users.journal_consolidation_with_history`` — was off by default, a « higher
cost » option nobody was told about: it was on for three accounts.

- The column's default becomes true: a new account lets its consolidation read.
- Existing accounts are switched on, in one statement. An account that had switched
  it off on purpose cannot be told from one that never opened the setting: the
  journal's settings keep the switch, and its help says what it does.
- The column's comment says what it now lets read (comments are part of the schema
  the replay gate compares, F042).

Nothing is read by this revision. What the switch opens is still bounded twice: by the
history's own switch (an account that keeps nothing has nothing to read) and by a share
of the consolidation slot's context window.

The downgrade restores the former default. It does NOT restore who had it off: that
was not kept, and an account switched on by this revision stays on.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c7e4a19d5b30"
down_revision: str | None = "0b9e504e2844"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "users"
_COLUMN = "journal_consolidation_with_history"
#: Frozen at this revision: the ORM column carries the same comment.
_COMMENT = "Let the consolidation read the last days of the exchange history."
_FORMER_COMMENT = "Allow consolidation to analyze conversation history (higher cost)."


def upgrade() -> None:
    """Default the switch to true, say what it opens, and switch the existing accounts on."""
    op.alter_column(
        _TABLE,
        _COLUMN,
        existing_type=sa.Boolean(),
        existing_nullable=False,
        server_default=sa.text("true"),
        comment=_COMMENT,
        existing_comment=_FORMER_COMMENT,
    )
    # One statement over one row per account: no vector, no join, no batch to resume.
    op.execute(sa.text(f"UPDATE {_TABLE} SET {_COLUMN} = true WHERE {_COLUMN} IS NOT TRUE"))


def downgrade() -> None:
    """Restore the former default and comment; who had the switch off was not kept."""
    op.alter_column(
        _TABLE,
        _COLUMN,
        existing_type=sa.Boolean(),
        existing_nullable=False,
        server_default=sa.text("false"),
        comment=_FORMER_COMMENT,
        existing_comment=_COMMENT,
    )
