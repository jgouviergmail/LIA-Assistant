"""A writing job may produce a figure: its kind, and the generated file it drew.

Revision ID: a41d7c9e52b6
Revises: c7b3ae4fe3ed
Create Date: 2026-12-04 04:00:00.000000

An image generated at the caret and a chart drawn from selected data are jobs of
the writing workspace, admitted under the assists' quotas and shown in the same
usage history. Two columns say what such a job is and where its picture lies:

* ``kind``: ``assist`` for every existing row (the server default), ``image`` or
  ``chart`` for a figure;
* ``figure_attachment_id``: the generated file of a finished figure. ``SET NULL``:
  the file follows the generated files' own lifetime, the receipt outlives it. A
  partial index serves that foreign-key action: a deleted file looks up the few
  figure rows, never the whole table.

Both are additive and nullable or defaulted: no row is rewritten beyond the
default, and the previous release reads the table unchanged.
"""

from alembic import op
import sqlalchemy as sa

revision: str = "a41d7c9e52b6"
down_revision: str | None = "c7b3ae4fe3ed"
branch_labels: str | None = None
depends_on: str | None = None

_TABLE = "writing_assist_jobs"
_KIND_CHECK = "ck_writing_assist_kind"
_FIGURE_INDEX = "ix_writing_assist_jobs_figure"


def upgrade() -> None:
    """Add the job's kind and its figure's file."""
    op.add_column(
        _TABLE,
        sa.Column("kind", sa.String(length=8), nullable=False, server_default="assist"),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "figure_attachment_id",
            sa.Uuid,
            sa.ForeignKey("attachments.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_check_constraint(_KIND_CHECK, _TABLE, "kind IN ('assist', 'image', 'chart')")
    op.create_index(
        _FIGURE_INDEX,
        _TABLE,
        ["figure_attachment_id"],
        postgresql_where=sa.text("figure_attachment_id IS NOT NULL"),
    )


def downgrade() -> None:
    """Drop the figures' columns.

    The figure jobs go first: without ``kind`` a finished one would read as a
    finished assist, naming a proposal that never existed. Their pictures stay
    among the generated files, their spend in the ledger.
    """
    op.execute(sa.text(f"DELETE FROM {_TABLE} WHERE kind <> 'assist'"))
    op.drop_index(_FIGURE_INDEX, table_name=_TABLE)
    op.drop_constraint(_KIND_CHECK, _TABLE, type_="check")
    op.drop_column(_TABLE, "figure_attachment_id")
    op.drop_column(_TABLE, "kind")
