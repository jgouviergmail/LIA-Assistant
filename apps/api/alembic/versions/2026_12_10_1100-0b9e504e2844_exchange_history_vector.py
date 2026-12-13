"""The vector a turn computed for the person's message, kept beside their words (ADR-417).

Revision ID: 0b9e504e2844
Revises: 74a0848ef16a
Create Date: 2026-12-10 11:00:00.000000

A turn already computes one vector for the person's message, to choose the memories and
the journal entries it reads. Kept on the exchange it belongs to, that vector lets a later
turn find again the exchanges that resemble what the person now says, with no model call.

- ``exchange_history.embedding`` is NULL for every row at this revision: nothing is
  embedded by the upgrade (that would be one provider call per exchange). A row gains
  its vector when its own turn computes one, so the recall grows from this revision on,
  and what was adopted before it is found by its words alone.
- No index: a recall ranks one account's most recent embedded messages, no further than
  a bound, read through ``ix_exchange_history_owner_written``. An approximate index would
  have to be filtered by owner, turn and discussion afterwards.

The downgrade drops the column: the vectors are derived from words the row still holds.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

# revision identifiers, used by Alembic.
revision: str = "0b9e504e2844"
down_revision: str | None = "74a0848ef16a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM column carries the same width and comment.
_VECTOR_DIMENSIONS = 1536
_VECTOR_COMMENT = "The vector its turn computed for the person's message; NULL: none was."


def upgrade() -> None:
    """Add the vector column, empty."""
    op.add_column(
        "exchange_history",
        sa.Column("embedding", Vector(_VECTOR_DIMENSIONS), nullable=True, comment=_VECTOR_COMMENT),
    )


def downgrade() -> None:
    """Drop the vector column; the words it was computed from stay."""
    op.drop_column("exchange_history", "embedding")
