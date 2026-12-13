"""The sign-ins a person kept, one per site (ADR-403).

When the person takes the wheel of the browser to sign in, they may keep that sign-in: the
site's cookies, encrypted, loaded into a later task only when the agent goes to that site.
Unique per (account, site): keeping it again replaces it. Goes with the account (CASCADE),
untouched by a conversation reset, never exported (its rows are credentials).

Revision ID: e7b3c9d1f5a2
Revises: d4f7a2c9e1b3
Create Date: 2026-12-06 23:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e7b3c9d1f5a2"
down_revision: str | None = "d4f7a2c9e1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the kept sign-ins table."""
    op.create_table(
        "browser_site_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "site",
            sa.String(length=253),
            nullable=False,
            comment="Registrable domain of the cookies.",
        ),
        sa.Column(
            "cookies_encrypted",
            sa.Text(),
            nullable=False,
            comment="The site's cookies as JSON, Fernet-encrypted.",
        ),
        sa.Column(
            "last_used_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Last task that loaded it.",
        ),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="No longer loaded after this instant.",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "site", name="uq_browser_site_sessions_user_site"),
    )
    op.create_index(
        op.f("ix_browser_site_sessions_user_id"),
        "browser_site_sessions",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop the kept sign-ins — every kept site asks the person to sign in again."""
    op.drop_index(op.f("ix_browser_site_sessions_user_id"), table_name="browser_site_sessions")
    op.drop_table("browser_site_sessions")
