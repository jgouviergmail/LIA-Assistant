"""Per-event notification channels and the banner's notices (ADR-406).

Revision ID: d720f0ec4fd3
Revises: 77a522764a21
Create Date: 2026-12-07 19:00:00.000000

``notification_preferences`` holds, per account, only the channel switches the person
changed (``{event: {push|toast|banner: bool}}``); everything else reads as on.
``notification_notices`` holds the banner's unread notifications as POINTERS to the
chat message or the SMS they are about, cascading with them.

The SMS push switch moves into the grid. An account that had turned it off received
neither a push NOR the in-app toast (the whole fan-out was cancelled), so it lands on
``sms: {push: false, toast: false}``, and the key leaves ``users.sms_preferences``,
whose model forbids unknown keys. The downgrade writes the switch back from the grid;
a switch left ON had nothing to write (ON was, and stays, the default).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d720f0ec4fd3"
down_revision: str | None = "77a522764a21"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create both tables, then move the SMS push switch into the grid."""
    op.create_table(
        "notification_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            comment="The account whose choices these are.",
        ),
        sa.Column(
            "overrides",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="{event: {push|toast|banner: bool}} — only what the person switched.",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", name="uq_notification_preferences_user"),
    )
    op.create_table(
        "notification_notices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            comment="The account the notice waits for.",
        ),
        sa.Column(
            "event",
            sa.String(32),
            nullable=False,
            comment="The NotificationEvent it belongs to (its icon and label).",
        ),
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversation_messages.id", ondelete="CASCADE"),
            nullable=True,
            comment="The chat message it points at, when LIA archived one.",
        ),
        sa.Column(
            "sms_message_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="The received SMS it points at.",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "sms_message_id"],
            ["sms_messages.user_id", "sms_messages.id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "num_nonnulls(message_id, sms_message_id) = 1",
            name="ck_notification_notices_one_target",
        ),
    )
    op.create_index(
        "uq_notification_notices_message",
        "notification_notices",
        ["message_id"],
        unique=True,
        postgresql_where=sa.text("message_id IS NOT NULL"),
    )
    op.create_index(
        "uq_notification_notices_sms_message",
        "notification_notices",
        ["sms_message_id"],
        unique=True,
        postgresql_where=sa.text("sms_message_id IS NOT NULL"),
    )
    op.create_index(
        "ix_notification_notices_owner_recent",
        "notification_notices",
        ["user_id", "created_at", "id"],
    )
    op.execute(
        sa.text(
            "INSERT INTO notification_preferences (id, user_id, overrides, created_at, updated_at) "
            "SELECT gen_random_uuid(), id, "
            '\'{"sms": {"push": false, "toast": false}}\'::jsonb, now(), now() '
            "FROM users WHERE sms_preferences ->> 'push_enabled' = 'false'"
        )
    )
    op.execute(
        sa.text(
            "UPDATE users SET sms_preferences = sms_preferences - 'push_enabled' "
            "WHERE jsonb_typeof(sms_preferences) = 'object' AND sms_preferences ? 'push_enabled'"
        )
    )


def downgrade() -> None:
    """Write the SMS push switch back from the grid, then drop both tables."""
    op.execute(
        sa.text(
            "UPDATE users SET sms_preferences = "
            "(CASE WHEN jsonb_typeof(users.sms_preferences) = 'object' "
            "THEN users.sms_preferences ELSE '{}'::jsonb END) "
            "|| '{\"push_enabled\": false}'::jsonb "
            "FROM notification_preferences AS grid "
            "WHERE grid.user_id = users.id AND grid.overrides -> 'sms' ->> 'push' = 'false'"
        )
    )
    op.drop_index("ix_notification_notices_owner_recent", table_name="notification_notices")
    op.drop_index("uq_notification_notices_sms_message", table_name="notification_notices")
    op.drop_index("uq_notification_notices_message", table_name="notification_notices")
    op.drop_table("notification_notices")
    op.drop_table("notification_preferences")
