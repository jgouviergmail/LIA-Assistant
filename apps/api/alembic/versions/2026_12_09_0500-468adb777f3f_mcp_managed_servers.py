"""A personal MCP server managed by a platform (ADR-413).

Revision ID: 468adb777f3f
Revises: 947074d97c85
Create Date: 2026-12-09 05:00:00.000000

Three columns hold together — the platform (``managed_by``), its key for the server
(``managed_item``, a Composio toolkit slug) and its own facts (``managed_state``) — with
``auth_type = 'managed'``: a CHECK keeps them whole, and a partial unique index allows
one server per (account, platform, item). Every existing server is the person's own
(the three columns NULL, its authentication unchanged), so the CHECK holds on them as
they are. The downgrade drops the index, the CHECK and the columns — refused while a
managed server exists, whose ``managed`` authentication would outlive its platform.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "468adb777f3f"
down_revision: str | None = "947074d97c85"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Mirrored EXACTLY by ``src/domains/user_mcp/models.py`` (the replay check compares).
_MANAGED_BY_COMMENT = "The platform managing this server (composio); NULL: the person's own."
_MANAGED_ITEM_COMMENT = "The platform's key for this server (a Composio toolkit slug)."
_MANAGED_STATE_COMMENT = "The platform's own facts about this server (its session, its account)."
_MANAGED_TOGETHER = (
    "(managed_by IS NULL AND managed_item IS NULL AND auth_type <> 'managed') OR "
    "(managed_by IS NOT NULL AND managed_item IS NOT NULL AND auth_type = 'managed')"
)


def upgrade() -> None:
    """Add the platform columns, their CHECK and the one-per-item index."""
    op.add_column(
        "user_mcp_servers",
        sa.Column("managed_by", sa.String(length=32), nullable=True, comment=_MANAGED_BY_COMMENT),
    )
    op.add_column(
        "user_mcp_servers",
        sa.Column(
            "managed_item", sa.String(length=255), nullable=True, comment=_MANAGED_ITEM_COMMENT
        ),
    )
    op.add_column(
        "user_mcp_servers",
        sa.Column(
            "managed_state",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
            comment=_MANAGED_STATE_COMMENT,
        ),
    )
    op.create_check_constraint(
        "ck_user_mcp_servers_managed_together", "user_mcp_servers", _MANAGED_TOGETHER
    )
    op.create_index(
        "uq_user_mcp_servers_managed_item",
        "user_mcp_servers",
        ["user_id", "managed_by", "managed_item"],
        unique=True,
        postgresql_where=sa.text("managed_by IS NOT NULL"),
    )


def downgrade() -> None:
    """Drop the platform columns — refused while a managed server exists."""
    bind = op.get_bind()
    managed = bind.execute(
        sa.text("SELECT count(*) FROM user_mcp_servers WHERE managed_by IS NOT NULL")
    ).scalar_one()
    if managed:
        raise RuntimeError(
            f"{managed} managed MCP server(s) exist: disconnect them from their platform "
            "before downgrading, or their 'managed' authentication would outlive it."
        )
    op.drop_index("uq_user_mcp_servers_managed_item", table_name="user_mcp_servers")
    op.drop_constraint("ck_user_mcp_servers_managed_together", "user_mcp_servers", type_="check")
    op.drop_column("user_mcp_servers", "managed_state")
    op.drop_column("user_mcp_servers", "managed_item")
    op.drop_column("user_mcp_servers", "managed_by")
