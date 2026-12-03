"""A dispatched News call declares when it is lost; the metadata pass keeps a cursor.

Revision ID: 43e928db775a
Revises: f29b5d4ae867
Create Date: 2026-12-02 13:00:00.000000

``news_job_calls.dispatch_deadline_at`` is the instant past which a dispatched call can have
no executor left: its own wall clock, then the settlement margin. A worker killed during a
call (a reload, a deploy, an out-of-memory kill) used to leave the call dispatched for ever:
its account's work waited behind it, and it held one place of the instance's concurrency.
The sweep that closes such a call reads this column alone.

A call dispatched before this revision declared nothing. It receives a deadline one hour
after its dispatch: no slot's call lasts an hour, and the executor that sent it ran a code
this revision replaces.

``news_preferences.translation_scan_at`` and ``translation_scan_id`` are the account's
place in its backlog of unprepared articles: the metadata pass examines several articles and
resumes after the last one, so an article it could not prepare never hides one it can.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "43e928db775a"
down_revision: str | None = "f29b5d4ae867"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LEGACY_DEADLINE = sa.text(
    "UPDATE news_job_calls SET dispatch_deadline_at = dispatched_at + interval '1 hour' "
    "WHERE state = 'dispatched'"
)


def upgrade() -> None:
    """Add the call's declared deadline, with its sweep index, and the pass's cursor."""
    op.add_column(
        "news_job_calls",
        sa.Column("dispatch_deadline_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(_LEGACY_DEADLINE)
    op.create_check_constraint(
        "ck_news_call_dispatch_deadline",
        "news_job_calls",
        "state <> 'dispatched' OR dispatch_deadline_at IS NOT NULL",
    )
    op.create_index(
        "ix_news_call_lost",
        "news_job_calls",
        ["dispatch_deadline_at"],
        postgresql_where=sa.text("state = 'dispatched'"),
    )
    op.add_column(
        "news_preferences",
        sa.Column("translation_scan_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("news_preferences", sa.Column("translation_scan_id", sa.UUID(), nullable=True))
    op.create_check_constraint(
        "ck_news_preferences_translation_scan",
        "news_preferences",
        "(translation_scan_at IS NULL) = (translation_scan_id IS NULL)",
    )


def downgrade() -> None:
    """Remove the cursor and the deadline; a call lost afterwards waits for an operator again."""
    op.drop_constraint("ck_news_preferences_translation_scan", "news_preferences", type_="check")
    op.drop_column("news_preferences", "translation_scan_id")
    op.drop_column("news_preferences", "translation_scan_at")
    op.drop_index("ix_news_call_lost", table_name="news_job_calls")
    op.drop_constraint("ck_news_call_dispatch_deadline", "news_job_calls", type_="check")
    op.drop_column("news_job_calls", "dispatch_deadline_at")
