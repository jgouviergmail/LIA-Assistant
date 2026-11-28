"""Reconcile historical provenance and comment drift without removing records.

A local database stamped at the parent revision still had the two-subject
provenance schema and older comments, while replaying the current historical
chain already produced the canonical three-subject schema. Repair both paths
through a new revision; never rewrite an applied historical revision or stamp
over a missing migration.

Downgrade deliberately keeps the repaired schema: every object and comment
restored here already belongs to the canonical parent revision. Removing the
interest column on downgrade would destroy data and contradict that parent.

Revision ID: c7d29e4a6b81
Revises: 0b6a17f2c4d8
Create Date: 2026-11-17 09:00:00.000000
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c7d29e4a6b81"
down_revision = "0b6a17f2c4d8"
branch_labels = None
depends_on = None

_TABLE = "provenance_references"
_COMMENTS = {
    (
        "account_export_jobs",
        "scope",
    ): "Reserved for scope selection (tracked follow-up, ADR-145): {domains: [...]|null=all, from: iso|null, to: iso|null}. Currently always NULL — every export is full-account; router and builder do not read it yet.",
    (
        "heartbeat_notifications",
        "habit_offer_id",
    ): "Habit surfaced as a missed-routine offer, if any.",
    (
        "meeting_preferences",
        "default_template_ref",
    ): "builtin:<key> | user:<uuid> applied to every meeting; NULL = LIA chooses (ADR-259)",
    (
        "meeting_templates",
        "category",
    ): "TemplateCategory value; 'custom' unless the user files it elsewhere",
    ("meeting_templates", "builtin_key"): "The built-in this row was duplicated from, if any",
    ("meetings", "template_ref"): "builtin:<key> | user:<uuid> — what produced report_*",
    ("meetings", "template_name"): "Snapshot of the template name at synthesis time",
    ("meetings", "template_selection"): "auto | user | preference (TemplateSelection)",
    ("meetings", "template_selection_reason"): "The model's one-line justification when auto",
    (
        "meetings",
        "source_meeting_id",
    ): "New minutes produced from another meeting's transcript (reformat mode 'new')",
    (
        "peer_messages",
        "status",
    ): "pending | delivering | delivered | failed | cancelled (PeerMessageStatus).",
    (
        "phone_calls",
        "call_mode",
    ): "The mode an owner call ran under: delegated (Live) or direct; third-party calls are direct.",
    (
        "rag_documents",
        "mail_last_message_at",
    ): "Newest message of the rendered thread (change detection)",
    (
        "rag_mail_sources",
        "last_history_id",
    ): "Gmail history id the incremental path resumes from (ADR-262)",
    (
        "user_activity_days",
        "hour_counts",
    ): "Per-hour human-message counts for the day (no content).",
    (
        "users",
        "use_last_known_location",
    ): "Opt-in for using the persisted browser geolocation across all features (chat tools, scheduled actions, proactive jobs) when the live position is unavailable. False = home-only (default).",
    (
        "users",
        "live_preferences",
    ): "Live conversation preferences (interruptions, end of speech, result delivery, the provider the sessions open on).",
    (
        "workboard_tickets",
        "status",
    ): "idea | todo | in_progress | waiting | confirming | validating | done",
    (
        "workboard_tickets",
        "last_run_outcome",
    ): "success | waiting | confirming | failed | skipped_quota | skipped_busy",
}


def upgrade() -> None:
    """Restore the canonical parent contract atomically, preserving every row."""
    inspector = sa.inspect(op.get_bind())
    if "interest_id" not in {column["name"] for column in inspector.get_columns(_TABLE)}:
        op.add_column(_TABLE, sa.Column("interest_id", postgresql.UUID(), nullable=True))
    if not any(
        fk["constrained_columns"] == ["interest_id"] for fk in inspector.get_foreign_keys(_TABLE)
    ):
        op.create_foreign_key(
            "provenance_references_interest_id_fkey",
            _TABLE,
            "user_interests",
            ["interest_id"],
            ["id"],
            ondelete="CASCADE",
        )
    if "ix_provenance_interest" not in {index["name"] for index in inspector.get_indexes(_TABLE)}:
        op.create_index("ix_provenance_interest", _TABLE, ["interest_id", "captured_at"])
    # Alembic's structural comparison does not compare CHECK expressions.
    # Revalidate the complete invariant even when the column already exists.
    op.drop_constraint("ck_provenance_exactly_one_subject", _TABLE, type_="check")
    op.create_check_constraint(
        "ck_provenance_exactly_one_subject",
        _TABLE,
        "(journal_entry_id IS NOT NULL)::int + (memory_id IS NOT NULL)::int"
        " + (interest_id IS NOT NULL)::int = 1",
    )
    for (table, column), comment in _COMMENTS.items():
        op.alter_column(table, column, comment=comment)


def downgrade() -> None:
    """Keep the canonical parent schema and all interest provenance records."""
