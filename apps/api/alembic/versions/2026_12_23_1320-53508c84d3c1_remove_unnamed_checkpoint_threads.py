"""Checkpoint threads nothing names leave the database (ADR-022 amendment 2026-12-23).

Revision ID: 53508c84d3c1
Revises: 0ee340e9929e
Create Date: 2026-12-23 13:20:00.000000

A sub-loop (browser, skills, sub-agents, MCP servers) once saved its checkpoints under a
thread of its own, and a thread could outlive what named it. Those threads stayed: measured
read-only on 2026-12-23, ten on the production instance (seven of sub-loops, written from
July to mid-August 2026, and three bare identifiers of September; 1,757 checkpoints) and
forty-eight on the development one. Nothing reads them, and no door of today removes them:
every write is refused unless its thread is the runtime of a declared conversation
(``runtime_identity.checkpoint_identity``), and both the cleanup of a retired runtime and the
prune of an idle one start from a conversation.

A thread is NAMED when a conversation runs on it, deleted or not (``conversations.runtime_id``),
or when an operation that has not succeeded still owes its removal
(``conversation_operations.runtime_id``). Every other thread leaves the three tables LangGraph
keeps: its checkpoints, the values they point at, and their pending writes. The owner asked
for it on 2026-12-23, once each of those threads was confirmed to be named by nothing.

LangGraph creates its tables at the API's first start, not here: on a database that has never
served, there is nothing to remove and nothing is asked of a table that does not exist.

The downgrade restores nothing: what left was read by nothing.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "53508c84d3c1"
down_revision: str | None = "0ee340e9929e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: The three tables of LangGraph's PostgreSQL saver, each keyed by ``thread_id`` first.
_CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")

#: The threads something still names. Neither column is nullable, so ``NOT IN`` reads no NULL.
_NAMED_THREADS = """
    SELECT runtime_id::text FROM conversations
    UNION
    SELECT runtime_id::text FROM conversation_operations WHERE state <> 'succeeded'
"""


def upgrade() -> None:
    """Remove, from each table that exists, the rows of every thread nothing names."""
    bind = op.get_bind()
    for table in _CHECKPOINT_TABLES:
        if bind.execute(sa.text("SELECT to_regclass(:name)"), {"name": table}).scalar() is None:
            continue
        # A constant table name and a constant subquery: nothing a caller supplies.
        bind.execute(sa.text(f"DELETE FROM {table} WHERE thread_id NOT IN ({_NAMED_THREADS})"))


def downgrade() -> None:
    """Nothing to restore: the removed threads were read by nothing."""
