"""A graph execution says whether PostgreSQL attested its worker boot was alive.

Revision ID: e8d1c4a7b902
Revises: c63f9e1ad2b8
Create Date: 2026-12-04 18:00:00.000000

A worker killed outright (SIGKILL, out of memory, a segfault, a power cut) leaves its
graph execution occupying the account, and until now only the operator runbook freed it
(ADR-378: a death is never inferred from a delay). Each worker boot now holds, for its
whole life, a PostgreSQL session lock; its end is attested by the server when the
session ends (ADR-378 amendment 2026-12-04).

``liveness_attested`` is decided by the server in the admission's own transaction: true
only when the admitting boot held its lock at that instant. Only such a row is freed
without an operator once that lock is free. Every existing row, and every row admitted
by a release that never held the lock, reads false and keeps the operator path: during a
rolling deployment a new worker never takes an old one's executions for dead.

Additive: a column with a constant default (no table rewrite on PostgreSQL 11+); the
previous release neither reads nor writes it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e8d1c4a7b902"
down_revision: str | None = "c63f9e1ad2b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "conversation_executions"
_COLUMN = "liveness_attested"


def upgrade() -> None:
    """Add the attestation, false for every row already written."""
    op.add_column(
        _TABLE,
        sa.Column(
            _COLUMN,
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
            comment=(
                "PostgreSQL attested, in the admission's own transaction, that the admitting "
                "worker boot held its liveness lock: only such a graph execution is freed "
                "without an operator once that lock is free (ADR-378 amendment 2026-12-04)."
            ),
        ),
    )


def downgrade() -> None:
    """Drop the attestation: every occupied execution is the operator's again."""
    op.drop_column(_TABLE, _COLUMN)
