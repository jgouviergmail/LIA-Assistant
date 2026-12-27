"""The tables of an account lived in by a model (spec 2026-12-22).

Revision ID: caacf5a43f26
Revises: 6d387815212b
Create Date: 2026-12-24 15:19:35.811804

An administrator declares an ordinary account lived in by a model, which then lives there
by sessions it paces itself. Three tables keep that life, all leaving with the account
(``ON DELETE CASCADE``):

- ``residents``: one row per lived-in account — the administrator's switch and its pause,
  the next wake and why it is due, how the last session ended and when, the rest it asked
  for and its line, how far it has read, and the claim of the ONE session that may run
  (an owner token, the worker's boot, whether the server attested that boot alive:
  ADR-378).
- ``resident_sessions``: one row per wake, facts only, with the run its own model calls
  are billed under; a partial unique index holds one open session per account.
- ``resident_notes``: the notebook, one encrypted row per note.

The vocabularies (why a session started, how it ended) are stored by value and checked by
the server. No constraint names a column a foreign-key action touches (ADR-276).

The downgrade drops the three tables: the notebook and the journal of the sessions are
lost; what the model did in LIA (discussions, records, the usage ledger) stays.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "caacf5a43f26"
down_revision: str | None = "6d387815212b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_WAKE_TRIGGERS = ("birth", "clock", "arrival", "mail", "manual")
_SESSION_ENDS = (
    "rested",
    "step_cap",
    "no_gesture",
    "quota_blocked",
    "refused",
    "truncated",
    "failed",
    "stopped",
    "abandoned",
)
_DUE = "enabled AND paused_at IS NULL AND claim_token IS NULL"


def _enum(name: str, values: Sequence[str]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=16)


def upgrade() -> None:
    """Create the three tables, empty."""
    op.create_table(
        "resident_notes",
        sa.Column(
            "user_id",
            sa.UUID(),
            nullable=False,
            comment="The account whose notebook it is; the note leaves with it.",
        ),
        sa.Column(
            "position",
            sa.Integer(),
            nullable=False,
            comment="Its place in the notebook: notes are read in this order.",
        ),
        sa.Column(
            "text_encrypted", sa.Text(), nullable=False, comment="The note's words, encrypted."
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("position >= 0", name="ck_resident_notes_position"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "position", name="uq_resident_notes_position"),
    )
    op.create_table(
        "resident_sessions",
        sa.Column(
            "user_id",
            sa.UUID(),
            nullable=False,
            comment="The account that woke; the row leaves with it.",
        ),
        sa.Column(
            "trigger",
            _enum("resident_session_trigger", _WAKE_TRIGGERS),
            nullable=False,
            comment="Why it started.",
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "ended_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="NULL while the session runs.",
        ),
        sa.Column(
            "ending",
            _enum("resident_session_ending", _SESSION_ENDS),
            nullable=True,
            comment="How it ended.",
        ),
        sa.Column(
            "steps",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
            comment="Replies its model was asked for: the unit of the session's bound.",
        ),
        sa.Column(
            "turns",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
            comment="Turns it started with LIA.",
        ),
        sa.Column(
            "cards",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
            comment="Cards it answered.",
        ),
        sa.Column(
            "run_id",
            sa.String(length=255),
            nullable=False,
            comment="The run its own model calls are billed under: its cost is read by it.",
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(ending IS NULL) = (ended_at IS NULL)", name="ck_resident_sessions_ended"
        ),
        sa.CheckConstraint(
            "steps >= 0 AND turns >= 0 AND cards >= 0", name="ck_resident_sessions_counts"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_resident_sessions_account", "resident_sessions", ["user_id", "started_at"], unique=False
    )
    op.create_index(
        "uq_resident_sessions_open",
        "resident_sessions",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_table(
        "residents",
        sa.Column(
            "user_id",
            sa.UUID(),
            nullable=False,
            comment="The account lived in; the row leaves with it.",
        ),
        sa.Column(
            "enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
            comment="The administrator's switch: off, no session starts and every record stays.",
        ),
        sa.Column(
            "paused_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When an administrator paused it; NULL while it runs.",
        ),
        sa.Column(
            "pause_note_encrypted",
            sa.Text(),
            nullable=True,
            comment="The administrator's own words for the pause, encrypted.",
        ),
        sa.Column(
            "born_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When it was first declared lived in.",
        ),
        sa.Column(
            "next_wake_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When its next session is due: the instant it asked for, or an earlier one.",
        ),
        sa.Column(
            "wake_trigger",
            _enum("resident_wake_trigger", _WAKE_TRIGGERS),
            nullable=True,
            comment=(
                "Why the next wake is due, when something other than its own rest set it; "
                "NULL for the instant it asked for."
            ),
        ),
        sa.Column(
            "last_read_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="How far it has read what arrived for it; advanced by a read alone.",
        ),
        sa.Column(
            "rest_asked_seconds",
            sa.Integer(),
            nullable=True,
            comment="The rest it asked for when it last rested, before a bound held it.",
        ),
        sa.Column(
            "rest_line_encrypted",
            sa.Text(),
            nullable=True,
            comment="Its own line for its next wake, encrypted.",
        ),
        sa.Column(
            "last_ending",
            _enum("resident_last_ending", _SESSION_ENDS),
            nullable=True,
            comment="How its last session ended.",
        ),
        sa.Column(
            "last_ended_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When its last session ended: the minimal rest is counted from it.",
        ),
        sa.Column(
            "failures_in_a_row",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
            comment="Sessions that failed in a row; each lengthens the next rest.",
        ),
        sa.Column(
            "claim_token",
            sa.UUID(),
            nullable=True,
            comment="Owner token of the session running now; NULL while it sleeps.",
        ),
        sa.Column(
            "claimed_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When that session claimed the account.",
        ),
        sa.Column(
            "worker_boot_id",
            sa.UUID(),
            nullable=True,
            comment="The worker boot running that session.",
        ),
        sa.Column(
            "liveness_attested",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
            comment=(
                "PostgreSQL attested, in the transaction that created this claim, that its "
                "worker boot held its liveness lock: only such a claim is freed without an "
                "operator once that lock is free (ADR-378 amendment 2026-12-04)."
            ),
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(claim_token IS NULL) = (claimed_at IS NULL)"
            " AND (claim_token IS NULL) = (worker_boot_id IS NULL)"
            " AND (claim_token IS NOT NULL OR NOT liveness_attested)",
            name="ck_residents_claim",
        ),
        sa.CheckConstraint(
            "(last_ending IS NULL) = (last_ended_at IS NULL)", name="ck_residents_last_session"
        ),
        sa.CheckConstraint("failures_in_a_row >= 0", name="ck_residents_failures"),
        sa.CheckConstraint(
            "pause_note_encrypted IS NULL OR paused_at IS NOT NULL",
            name="ck_residents_pause_note",
        ),
        sa.CheckConstraint(
            "rest_asked_seconds IS NULL OR rest_asked_seconds >= 0",
            name="ck_residents_rest_asked",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_residents_user"),
    )
    op.create_index(
        "ix_residents_due",
        "residents",
        ["next_wake_at"],
        unique=False,
        postgresql_where=sa.text(_DUE),
    )


def downgrade() -> None:
    """Drop the three tables: the notebook and the journal of the sessions are lost."""
    op.drop_index("ix_residents_due", table_name="residents", postgresql_where=sa.text(_DUE))
    op.drop_table("residents")
    op.drop_index(
        "uq_resident_sessions_open",
        table_name="resident_sessions",
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.drop_index("ix_resident_sessions_account", table_name="resident_sessions")
    op.drop_table("resident_sessions")
    op.drop_table("resident_notes")
