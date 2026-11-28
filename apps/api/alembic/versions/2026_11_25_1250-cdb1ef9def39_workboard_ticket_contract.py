"""Workboard contract « Terminé quand… » (lot 29b): when a ticket is done, and its last check.

Revision ID: cdb1ef9def39
Revises: 96d4ac3b80f9
Create Date: 2026-11-25 12:50:00.000000

Three columns on ``workboard_tickets``:

- ``done_when`` — the owner's acceptance criteria, one per line, NULL for a ticket
  that has none: every run that ends is checked against it;
- ``close_when_met`` — the owner's choice for THIS ticket: a kept contract closes
  it instead of waiting for their validation (the owner's decision Q3, 2026-11-16).
  ``false`` for every existing ticket, which keeps today's behaviour;
- ``contract_verdict`` — the last check, as ``domains/workboard/contract.py``
  writes and reads it. ``JSONB(none_as_null=True)``: « no verdict » is SQL NULL,
  never the JSON ``null`` an ``IS NULL`` would not match.

Additive: no row is rewritten (the server default fills ``close_when_met``), and
a downgrade drops the three columns with what they held.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "cdb1ef9def39"
down_revision: str | None = "96d4ac3b80f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the contract, the owner's choice and the last verdict."""
    op.add_column(
        "workboard_tickets",
        sa.Column(
            "done_when",
            sa.Text(),
            nullable=True,
            comment=(
                "When the ticket is done, one criterion per line — the owner's words; "
                "each run that ends is checked against it (lot 29b)."
            ),
        ),
    )
    op.add_column(
        "workboard_tickets",
        sa.Column(
            "close_when_met",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="Whether a kept contract closes the ticket instead of asking for validation.",
        ),
    )
    op.add_column(
        "workboard_tickets",
        sa.Column(
            "contract_verdict",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
            comment=(
                "The last check of the contract: outcome, criteria, question, reason, "
                "passes, run_id. NULL until a run is checked, and once a person reopens it."
            ),
        ),
    )


def downgrade() -> None:
    """Drop the three columns; every ticket keeps its words and its column."""
    op.drop_column("workboard_tickets", "contract_verdict")
    op.drop_column("workboard_tickets", "close_when_met")
    op.drop_column("workboard_tickets", "done_when")
