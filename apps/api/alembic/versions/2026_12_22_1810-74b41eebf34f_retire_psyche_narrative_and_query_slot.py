"""The weekly psyche narrative and the query_agent model slot leave what they stored.

Revision ID: 74b41eebf34f
Revises: 35eb3a80c073
Create Date: 2026-12-22 18:10:00.000000

Two retirements decided by the owner on 2026-12-22, each of something no code reads any more
(ADR-107 amendment 2026-12-22 (b)):

- ``psyche_states.narrative_identity`` held a first-person text a Sunday job wrote for every
  account with the psyche on. No screen showed it, no prompt read it, and its model spend
  reached no ledger. The job, its prompt and the column leave together.
- ``llm_config_overrides`` may hold a row for ``query_agent``, the slot of a compiled agent
  that was registered at boot and that nothing ever asked for. The slot left the registry;
  its row would be loaded by the override cache and read by nothing.

The downgrade puts the column back as it stood (nullable text, the comment the catalogue
carried). The narratives are not restored: the job that wrote them is gone, and the code a
downgrade returns to writes them again on its next Sunday. The override row is not restored
either: it was an administrator's choice, which a migration cannot know; the slot that code
knows runs on its shipped default until someone sets it again.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "74b41eebf34f"
down_revision: str | None = "35eb3a80c073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RETIRED_SLOT = "query_agent"


def upgrade() -> None:
    """Drop the narrative column, then the retired slot's override row."""
    op.drop_column("psyche_states", "narrative_identity")
    op.execute(
        sa.text("DELETE FROM llm_config_overrides WHERE llm_type = :slot").bindparams(
            slot=_RETIRED_SLOT
        )
    )


def downgrade() -> None:
    """Put the column back, empty; the override row is an administrator's to set again."""
    op.add_column(
        "psyche_states",
        sa.Column(
            "narrative_identity",
            sa.Text(),
            nullable=True,
            comment="AI's self-narrative text (generated monthly, Iteration 5).",
        ),
    )
