"""A heartbeat notification keeps when the person answered it (ADR-375 amendment).

Revision ID: 5e1c8a3f9b74
Revises: a3d9f6c2e815
Create Date: 2026-12-08 10:00:00.000000

A thumb was the only reaction a heartbeat notification could carry, and nobody
gives one (development instance, 2026-12-08: none on the last hundred). Three
notifications in four end with a question, and its answer is typed in the chat:
``replied_at`` keeps the instant the person's own next message directly followed
the notification in its discussion. Whoever reads it applies the freshness
window; the column stores the instant as it happened.

The rows already sent are read from the discussions that still hold them: a
notification whose archived card is directly followed by a message the person
wrote takes that message's instant. The same reading the turn applies from now
on (``heartbeat.engagement.note_reply``): a routine's instruction, an approval
of a pending card and a voice-only exchange are not answers, and a discussion
reset since leaves its notifications unanswered rather than guessed.

The ``trigger`` column's comment also names the third value its writer has
produced since ADR-281 (``moment``).

The downgrade drops the column: the instants are derived from the discussions.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5e1c8a3f9b74"
down_revision: str | None = "a3d9f6c2e815"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM columns carry the same comments.
_REPLIED_COMMENT = "When the person's next own message directly followed this notification."
_TRIGGER_COMMENT = "tick | push | moment — what triggered this decision."
_TRIGGER_COMMENT_BEFORE = "tick | push — what triggered this decision."

#: The notification's archived card, the next row the person could see after it,
#: and the instant of that row when the person wrote it themselves.
BACKFILL = """
UPDATE heartbeat_notifications AS h
SET replied_at = reply.created_at
FROM conversation_messages AS card
JOIN LATERAL (
    SELECT following.role, following.created_at, following.message_metadata
    FROM conversation_messages AS following
    WHERE following.conversation_id = card.conversation_id
      AND following.hidden IS FALSE
      AND (following.created_at, following.id) > (card.created_at, card.id)
    ORDER BY following.created_at, following.id
    LIMIT 1
) AS reply ON TRUE
WHERE card.hidden IS FALSE
  AND card.message_metadata ->> 'type' = 'proactive_heartbeat'
  AND card.message_metadata ->> 'target_id' = h.id::text
  AND reply.role = 'user'
  AND reply.message_metadata ->> 'is_automated_source' IS DISTINCT FROM 'true'
  AND reply.message_metadata ->> 'hitl_response' IS DISTINCT FROM 'true'
  AND reply.message_metadata ->> 'type' IS DISTINCT FROM 'live_turn'
"""


def upgrade() -> None:
    """Add the reply instant, read it from the discussions, and name the third trigger."""
    op.add_column(
        "heartbeat_notifications",
        sa.Column(
            "replied_at", sa.DateTime(timezone=True), nullable=True, comment=_REPLIED_COMMENT
        ),
    )
    op.execute(sa.text(BACKFILL))
    op.alter_column(
        "heartbeat_notifications",
        "trigger",
        existing_type=sa.String(length=16),
        existing_nullable=False,
        existing_server_default="tick",
        comment=_TRIGGER_COMMENT,
        existing_comment=_TRIGGER_COMMENT_BEFORE,
    )


def downgrade() -> None:
    """Drop the reply instant and restore the comment the column carried."""
    op.alter_column(
        "heartbeat_notifications",
        "trigger",
        existing_type=sa.String(length=16),
        existing_nullable=False,
        existing_server_default="tick",
        comment=_TRIGGER_COMMENT_BEFORE,
        existing_comment=_TRIGGER_COMMENT,
    )
    op.drop_column("heartbeat_notifications", "replied_at")
