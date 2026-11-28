"""SMS sending: the person may send the iPhone's commands to another address they prove theirs.

``sms_sending_settings`` gains the chosen address (encrypted; NULL keeps the mailbox's own) and
a change in flight: the address to prove, the owner-keyed digest of the code e-mailed to it,
when that code left and the wrong codes typed since — the first three set together.

``destination_digest`` now covers the sender AND the destination, both of which the Shortcut
depends on: an activation confirmed before this revision reads « changed » once, and the person
confirms their Shortcut again. Nothing is backfilled.

Revision ID: b8f2d6c41e73
Revises: 2e1c95ce6744
"""

import sqlalchemy as sa
from alembic import op

revision = "b8f2d6c41e73"
down_revision = "2e1c95ce6744"
branch_labels = None
depends_on = None

_TABLE = "sms_sending_settings"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("destination_encrypted", sa.Text(), nullable=True))
    op.add_column(_TABLE, sa.Column("pending_destination_encrypted", sa.Text(), nullable=True))
    op.add_column(_TABLE, sa.Column("pending_code_digest", sa.String(64), nullable=True))
    op.add_column(
        _TABLE, sa.Column("pending_sent_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        _TABLE,
        sa.Column("pending_attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_check_constraint(
        "ck_sms_sending_settings_pending_whole",
        _TABLE,
        "(pending_destination_encrypted IS NULL) = (pending_code_digest IS NULL) "
        "AND (pending_code_digest IS NULL) = (pending_sent_at IS NULL)",
    )
    op.create_check_constraint(
        "ck_sms_sending_settings_pending_attempts", _TABLE, "pending_attempts >= 0"
    )


def downgrade() -> None:
    op.drop_constraint("ck_sms_sending_settings_pending_attempts", _TABLE, type_="check")
    op.drop_constraint("ck_sms_sending_settings_pending_whole", _TABLE, type_="check")
    op.drop_column(_TABLE, "pending_attempts")
    op.drop_column(_TABLE, "pending_sent_at")
    op.drop_column(_TABLE, "pending_code_digest")
    op.drop_column(_TABLE, "pending_destination_encrypted")
    op.drop_column(_TABLE, "destination_encrypted")
