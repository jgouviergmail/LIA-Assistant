"""Workboard feedback lanes (ADR-276): a mark on the ticket, held by the administration.

Every board gains two built-in lanes, « Idées » and « Bugs ». A lane is a MARK on
the ticket and not a category of each account (owner, 2026-12-22): an
administrator reads ONE « Bugs » lane for the whole instance, and nothing is
created or caught up account by account. Three shapes carry the decision:

- ``workboard_tickets.feedback_lane`` is **nullable, with no constraint tying it
  to ``category_id`` or to the holder**. « A ticket of a built-in lane has no
  category and is held by the administration » is the service's rule: a
  foreign-key action already touches ``category_id`` and ``assignee_user_id``,
  and a ``CHECK`` spanning them cannot be deferred (the lesson
  ``peer_connection_id`` taught this table).
- the administration is a third KIND of holder (``assignee_kind = 'admin'``) and
  a fourth kind of actor, never an account: ``assignee_user_id`` stays NULL, so
  an administrator leaving releases nothing. The four column comments that spell
  those vocabularies are rewritten to say it.
- ``ix_workboard_tickets_admin_held`` is **partial**: an administrator's board
  reads « owned, or held, or held by the administration », and that third arm
  names no account — without an index of its own it would turn every board read,
  of every account, into a scan of the table.

``created_run_id`` is the chat turn that created the ticket, as wide as the
registers store a run id: a defect reported from the chat can be replayed from
them.

Additive: no existing row is rewritten, every ticket starts in no lane. The
downgrade hands the administration's tickets back to their owners (the stored
NULL holder already means « the owner ») and files an administrator's comments
and history entries under ``peer``, the closest kind the earlier vocabulary has;
the lane marks and the turn references are lost.

Revision ID: ef8167a574bf
Revises: 4ad8d080417d
Create Date: 2026-12-23 23:36:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ef8167a574bf"
down_revision: str | None = "4ad8d080417d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LANE_COMMENT = (
    "ideas | bugs — the built-in lane it is filed in, held by the administration; NULL for none."
)
_TURN_COMMENT = (
    "run_id of the chat turn that created it (registers join key); NULL when made on the board."
)

#: (table, column, length, comment before, comment after) — the four columns
#: that spell who holds a ticket and who acted on it.
_KIND_COMMENTS: tuple[tuple[str, str, int, str, str], ...] = (
    (
        "workboard_tickets",
        "assignee_kind",
        10,
        "human | lia — whose hands, or whose assistant.",
        "human | lia | admin — whose hands, whose assistant, or the administration.",
    ),
    (
        "workboard_tickets",
        "created_by",
        10,
        "user | lia | peer — who created it.",
        "user | lia | peer | admin — who created it.",
    ),
    ("workboard_comments", "author_kind", 10, "user | lia | peer", "user | lia | peer | admin"),
    ("workboard_ticket_events", "actor_kind", 10, "user | lia | peer", "user | lia | peer | admin"),
)


def upgrade() -> None:
    """Add the lane mark, the turn reference and the administration's index."""
    op.add_column(
        "workboard_tickets",
        sa.Column("feedback_lane", sa.String(length=10), nullable=True, comment=_LANE_COMMENT),
    )
    op.add_column(
        "workboard_tickets",
        sa.Column("created_run_id", sa.String(length=100), nullable=True, comment=_TURN_COMMENT),
    )
    op.create_index(
        "ix_workboard_tickets_admin_held",
        "workboard_tickets",
        ["feedback_lane", "status"],
        unique=False,
        postgresql_where=sa.text("assignee_kind = 'admin'"),
    )
    for table, column, length, before, after in _KIND_COMMENTS:
        op.alter_column(
            table,
            column,
            existing_type=sa.String(length=length),
            existing_nullable=False,
            existing_comment=before,
            comment=after,
        )


def downgrade() -> None:
    """Hand the administration's tickets back to their owners, then drop the lanes."""
    op.execute("UPDATE workboard_tickets SET assignee_kind = 'human' WHERE assignee_kind = 'admin'")
    op.execute("UPDATE workboard_comments SET author_kind = 'peer' WHERE author_kind = 'admin'")
    op.execute("UPDATE workboard_ticket_events SET actor_kind = 'peer' WHERE actor_kind = 'admin'")
    for table, column, length, before, after in reversed(_KIND_COMMENTS):
        op.alter_column(
            table,
            column,
            existing_type=sa.String(length=length),
            existing_nullable=False,
            existing_comment=after,
            comment=before,
        )
    op.drop_index("ix_workboard_tickets_admin_held", table_name="workboard_tickets")
    op.drop_column("workboard_tickets", "created_run_id")
    op.drop_column("workboard_tickets", "feedback_lane")
