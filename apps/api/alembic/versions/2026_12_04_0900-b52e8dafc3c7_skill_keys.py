"""A person's keys for a skill, or for a plugin's skills: a variable bound to one host.

Revision ID: b52e8dafc3c7
Revises: a41d7c9e52b6
Create Date: 2026-12-04 09:00:00.000000

A skill's command often calls a service that wants a key. The person types it in the
skill's (or the plugin's) own screen: the NAME the command reads from its environment,
the HOST it may travel to, the header it travels in, and the key — Fernet-encrypted at
rest (ADR-327 amendment 2026-12-04). The key never enters the sandbox: a command holds a
per-run token the egress proxy swaps on that host alone (ADR-298).

One row belongs to ONE scope: a skill (``skill_id``) or a plugin (``plugin_id``), whose
skills all read it. ``ck_skill_keys_one_scope`` spans those two columns, and ADR-276
forbids a CHECK across columns a foreign-key action can TOUCH — which neither can here:
both actions are ``CASCADE``, so a deleted skill or plugin deletes the row and no
intermediate state is ever checked (proven on PostgreSQL by an INSERT then a DELETE of
each parent, ``tests/integration/domains/skills/test_skill_keys_db.py``).

A name is unique per account and scope (two partial unique indexes): a second write of
the same name replaces the key. The indexes on the two scope columns also serve the
cascade.

Additive: a new table, nothing rewritten; the previous release never reads it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b52e8dafc3c7"
down_revision: str | None = "a41d7c9e52b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "skill_keys"
_NAME_COMMENT = "The environment variable a command reads (uppercase letters, digits, underscores)."
_HOST_COMMENT = (
    "The exact lowercase hostname the key may travel to — the proxy swaps it there alone."
)
_HEADER_COMMENT = "The header the key may travel in; the address's query is always covered."
_VALUE_COMMENT = "The key, Fernet-encrypted. Never returned by the API, never handed to a sandbox."


def upgrade() -> None:
    """Create the skill keys table."""
    op.create_table(
        _TABLE,
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("plugin_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=64), nullable=False, comment=_NAME_COMMENT),
        sa.Column("host", sa.String(length=253), nullable=False, comment=_HOST_COMMENT),
        sa.Column("header_name", sa.String(length=64), nullable=False, comment=_HEADER_COMMENT),
        sa.Column("encrypted_value", sa.Text(), nullable=False, comment=_VALUE_COMMENT),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plugin_id"], ["user_plugins.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "(skill_id IS NULL) <> (plugin_id IS NULL)", name="ck_skill_keys_one_scope"
        ),
    )
    op.create_index(op.f("ix_skill_keys_user_id"), _TABLE, ["user_id"], unique=False)
    op.create_index(op.f("ix_skill_keys_skill_id"), _TABLE, ["skill_id"], unique=False)
    op.create_index(op.f("ix_skill_keys_plugin_id"), _TABLE, ["plugin_id"], unique=False)
    op.create_index(
        "uq_skill_keys_skill_name",
        _TABLE,
        ["user_id", "skill_id", "name"],
        unique=True,
        postgresql_where=sa.text("skill_id IS NOT NULL"),
    )
    op.create_index(
        "uq_skill_keys_plugin_name",
        _TABLE,
        ["user_id", "plugin_id", "name"],
        unique=True,
        postgresql_where=sa.text("plugin_id IS NOT NULL"),
    )


def downgrade() -> None:
    """Drop the skill keys table — the keys are lost, every command runs without them."""
    op.drop_index("uq_skill_keys_plugin_name", table_name=_TABLE)
    op.drop_index("uq_skill_keys_skill_name", table_name=_TABLE)
    op.drop_index(op.f("ix_skill_keys_plugin_id"), table_name=_TABLE)
    op.drop_index(op.f("ix_skill_keys_skill_id"), table_name=_TABLE)
    op.drop_index(op.f("ix_skill_keys_user_id"), table_name=_TABLE)
    op.drop_table(_TABLE)
