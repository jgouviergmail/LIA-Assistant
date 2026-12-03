"""News jobs accept the two acts of a fact-check.

Revision ID: 334305640562
Revises: 43e928db775a
Create Date: 2026-12-02 15:00:00.000000

A fact-check is two paid acts, each a durable News job of its own: ``claims`` lists an
article's testable claims, ``fact_check`` gives them a verdict from what the reference
sources returned. ``news_jobs.operation`` is a closed vocabulary held by a CHECK: the two
values join it.

The downgrade removes the jobs the former code cannot read (an undeclared member raises on
every unfiltered read of the table). Their calls stay, with no job: the money facts outlive
the words, as for any erased job.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "334305640562"
down_revision: str | None = "43e928db775a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FORMER = (
    "translate_metadata",
    "translate_body",
    "digest",
    "classify",
    "group",
    "summarize",
    "explain",
    "question",
    "compare",
)
_FACT = ("claims", "fact_check")


def _vocabulary(values: Sequence[str]) -> str:
    listed = ", ".join(f"'{value}'" for value in values)
    return f"operation IN ({listed})"


def upgrade() -> None:
    """Admit the two fact-check operations."""
    op.drop_constraint("news_operation", "news_jobs", type_="check")
    op.create_check_constraint("news_operation", "news_jobs", _vocabulary((*_FORMER, *_FACT)))


def downgrade() -> None:
    """Remove the fact-check jobs, then close the vocabulary again."""
    op.execute(sa.text("DELETE FROM news_jobs WHERE operation IN ('claims', 'fact_check')"))
    op.drop_constraint("news_operation", "news_jobs", type_="check")
    op.create_check_constraint("news_operation", "news_jobs", _vocabulary(_FORMER))
