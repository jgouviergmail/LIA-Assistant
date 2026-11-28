"""Workboard « comes after » (lot 29a): an order between two tickets of one board.

Revision ID: 96d4ac3b80f9
Revises: 4ba5bfe44bd5
Create Date: 2026-11-25 03:40:00.000000

One table, ``workboard_ticket_links`` (``WorkboardTicketLink``): « this ticket comes
after that one ». Distinct from ``parent_id``, which decomposes a task — a link
ORDERS two tickets, and the sweep takes a ticket only once every ticket it comes
after is done.

Three shapes carry a decision:

- both foreign keys **CASCADE**: a deleted ticket takes its links with it, and the
  ticket that waited for it no longer does (the history says so first);
- the pair is **unique**, leading with the follower, so it also serves « what does
  this ticket wait for » — the sweep's and the brief's question — and the other
  end's own index serves « what waits for it » and the cascade;
- a ticket never comes after itself (``CHECK``). It spans the two columns, which the
  ticket table forbids, because a SET NULL there leaves an intermediate row the check
  rejects; here a cascade DELETES the row, so the check never meets one.

The event log learns two kinds (``link_added``, ``link_removed``): its ``kind``
comment is the model's derived vocabulary, rewritten here so the two agree.

Additive and empty: no existing row is rewritten, no ticket waits on anything.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "96d4ac3b80f9"
down_revision: str | None = "4ba5bfe44bd5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS_BEFORE = (
    "created | status_changed | assigned | priority_changed | dates_changed "
    "| run_started | run_finished | follow_changed"
)
_KINDS_AFTER = f"{_KINDS_BEFORE} | link_added | link_removed"


def upgrade() -> None:
    """Create the links table and teach the event log its two new kinds."""
    op.create_table(
        "workboard_ticket_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "predecessor_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="The ticket that must be done first.",
        ),
        sa.Column(
            "successor_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="The ticket that waits for it.",
        ),
        # Written by the application, no server default (the event log's pattern).
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="When the order was set (UTC).",
        ),
        sa.CheckConstraint(
            "successor_id <> predecessor_id", name="ck_workboard_ticket_links_not_self"
        ),
        sa.ForeignKeyConstraint(["predecessor_id"], ["workboard_tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["successor_id"], ["workboard_tickets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "successor_id", "predecessor_id", name="uq_workboard_ticket_links_pair"
        ),
    )
    op.create_index(
        "ix_workboard_ticket_links_predecessor_id",
        "workboard_ticket_links",
        ["predecessor_id"],
        unique=False,
    )
    op.alter_column(
        "workboard_ticket_events",
        "kind",
        existing_type=sa.String(length=20),
        existing_nullable=False,
        comment=_KINDS_AFTER,
        existing_comment=_KINDS_BEFORE,
    )


def downgrade() -> None:
    """Drop the order; every ticket stays, waiting on nothing.

    The history entries of the two kinds stay too: they are what people did, and
    the panel names them from the locales whatever the schema says.
    """
    op.alter_column(
        "workboard_ticket_events",
        "kind",
        existing_type=sa.String(length=20),
        existing_nullable=False,
        comment=_KINDS_BEFORE,
        existing_comment=_KINDS_AFTER,
    )
    op.drop_index("ix_workboard_ticket_links_predecessor_id", table_name="workboard_ticket_links")
    op.drop_table("workboard_ticket_links")
