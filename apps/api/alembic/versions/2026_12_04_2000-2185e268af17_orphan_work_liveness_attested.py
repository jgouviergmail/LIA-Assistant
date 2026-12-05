"""Every durable claim a worker holds says whether PostgreSQL attested its boot was alive.

Revision ID: 2185e268af17
Revises: e8d1c4a7b902
Create Date: 2026-12-04 20:00:00.000000

The graph execution was the first claim a dead worker's account could be freed of
without an operator (``e8d1c4a7b902``). A worker killed outright leaves others too, each
until now the operator's alone (ADR-378 amendment 2026-12-04): a Live contribution, a
coaching or training slot, an upload being written, a writer of the account's
directory, a RAG path being written or removed.

Each claim now records, decided by the server in the transaction that creates it,
whether its boot held its liveness lock at that instant. Only such a claim is freed
without an operator once that lock is free. Every existing row, and every claim made by
a release that never held the lock, reads false and keeps the operator path: during a
rolling deployment a new worker never takes an old one's work for orphaned.

Additive: columns with a constant default (no table rewrite on PostgreSQL 11+); the
previous release neither reads nor writes them.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2185e268af17"
down_revision: str | None = "e8d1c4a7b902"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COMMENT = (
    "PostgreSQL attested, in the transaction that created this claim, that its worker "
    "boot held its liveness lock: only such a claim is freed without an operator once "
    "that lock is free (ADR-378 amendment 2026-12-04)."
)

#: Each claim table and its attestation column.
_COLUMNS: tuple[tuple[str, str], ...] = (
    ("conversation_reservation_work", "liveness_attested"),
    ("focus_executions", "liveness_attested"),
    ("training_executions", "liveness_attested"),
    ("account_file_writers", "liveness_attested"),
    ("attachments", "io_liveness_attested"),
    ("rag_file_intents", "liveness_attested"),
)


def upgrade() -> None:
    """Add each attestation, false for every row already written."""
    for table, column in _COLUMNS:
        op.add_column(
            table,
            sa.Column(
                column,
                sa.Boolean(),
                server_default=sa.text("false"),
                nullable=False,
                comment=_COMMENT,
            ),
        )


def downgrade() -> None:
    """Drop the attestations: every unfinished claim is the operator's again."""
    for table, column in reversed(_COLUMNS):
        op.drop_column(table, column)
