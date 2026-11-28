"""Keep reviewed mail formatting with its erasable rehearsal preview."""

import sqlalchemy as sa
from alembic import op

revision: str = "b3e7619a0f52"
down_revision: str | None = "a9320c57de14"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Existing previews retain their plain text and source authority."""
    op.add_column("training_mail_payloads", sa.Column("html_encrypted", sa.Text(), nullable=True))


def downgrade() -> None:
    """The plain text remains readable after removing the optional presentation."""
    op.drop_column("training_mail_payloads", "html_encrypted")
