"""Pin every active directive; stamp what the consolidation compared (ADR-405).

Revision ID: 77a522764a21
Revises: fe468ff245d8
Create Date: 2026-12-07 17:00:00.000000

A memory's pin now protects it from forgetting (the retention purge) and from
nothing else, and the category shield that kept every ``procedural`` memory out of
the purge is withdrawn. Some active directives were never pinned: rows created
before the creation pin of 2026-10-05, and rows the person unpinned since. For both,
unpinning only lifted the lock on automated edits, never the purge shield. They
were purge-proof by their category alone, so the upgrade pins them, and no row
changes its forgetting behaviour.

``consolidation_checked_at`` marks when the daily consolidation last compared a
memory with its near-duplicates; NULL means "to compare". Every existing row starts
NULL, so the first run after the upgrade compares the whole store once, which is
what every run did until now.

The downgrade drops the column and keeps the pins. The rows the upgrade pinned
cannot be told apart from the rows already pinned, and unpinning a directive its
owner may have pinned since would destroy a decision (precedent: ``b62a8d193f04``).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "77a522764a21"
down_revision: str | None = "fe468ff245d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM column carries the same comment.
_COMMENT = (
    "When the daily consolidation last compared this memory with its neighbours; "
    "NULL = to compare."
)


def upgrade() -> None:
    """Add the comparison stamp, then pin every active directive."""
    op.add_column(
        "memories",
        sa.Column(
            "consolidation_checked_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=_COMMENT,
        ),
    )
    op.execute(
        sa.text(
            "UPDATE memories SET pinned = true "
            "WHERE category = 'procedural' AND invalidated_at IS NULL AND pinned = false"
        )
    )


def downgrade() -> None:
    """Drop the stamp and keep the pins (see the module docstring)."""
    op.drop_column("memories", "consolidation_checked_at")
