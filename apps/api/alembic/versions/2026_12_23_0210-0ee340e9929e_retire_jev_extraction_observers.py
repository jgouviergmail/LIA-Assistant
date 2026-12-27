"""The four JEV extraction observers leave what they stored (ADR-325 amendment 2026-12-23 (b)).

Revision ID: 0ee340e9929e
Revises: 769d8f3cb045
Create Date: 2026-12-23 02:10:00.000000

Since September 2026 four usages asked the decision provider, beside each extractor (memory,
interests, journal, open loops), whether the exchange held anything to extract, and filed
their verdict beside what the extractor proposed. They never decided anything, and nothing
was built on what they measured. The owner retired them on 2026-12-23: a decision ships as
one usage that applies, switched on and read after the fact, never as an observer.

What leaves with them:

- their four switches in ``system_settings`` — stored by member name, and the code that boots
  after this revision no longer declares those members: an unfiltered read of the table would
  raise ``LookupError`` on such a row;
- the rows an administrator stored for their four model slots in ``llm_config_overrides``,
  which the override cache would load and nothing read;
- the counts filed under their names in the daily counters, which the statistics read would
  skip for ever;
- ``jev_observer_agreement_daily``, the counter only they wrote.

The downgrade puts the table back as ``c2b92b47d7f5`` created it, empty. The switches, the slot
rows and the counts are not restored: the former code reads a missing switch as off and a
missing slot row as that slot's default, and a count is not something a migration can know.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0ee340e9929e"
down_revision: str | None = "769d8f3cb045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS = ("memory", "interests", "journal", "open_loops")
#: A switch is stored under its enum member's NAME (``native_enum=False``).
RETIRED_KEYS = tuple(f"JEV_OBSERVE_{kind.upper()}_ENABLED" for kind in _KINDS)
RETIRED_SLOTS = tuple(f"jev_observe_{kind}" for kind in _KINDS)
RETIRED_USAGES = tuple(f"observe_{kind}" for kind in _KINDS)
#: The daily counters that stay, each keyed by a ``usage`` column.
_COUNTERS = (
    "jev_judgement_daily",
    "jev_outcome_daily",
    "jev_fallback_agreement_daily",
    "jev_tally_daily",
)

#: What ``c2b92b47d7f5`` wrote on the table's columns, restored by the downgrade.
_USAGE = "The JEV usage (JevUsage value) the row counts for."
_DAY = "The UTC day the counted events happened on."
_COUNT = "How many events this key counted that day, summed across workers."
_VERDICT = "The observer's answer: useful, empty or uncertain."
_PROPOSED = "Whether the extractor itself proposed anything (its own parse)."
_AGREEMENT_BUCKET = "floor(confidence x 100) of the observer's verdict."


def _delete(table: str, column: str, values: Sequence[str]) -> None:
    """Delete the rows of ``table`` whose ``column`` holds one of ``values``."""
    rows = sa.table(table, sa.column(column, sa.String()))
    op.execute(sa.delete(rows).where(rows.c[column].in_(values)))


def upgrade() -> None:
    """Remove the observers' switches, slot rows and counts, then their own counter."""
    _delete("system_settings", "key", RETIRED_KEYS)
    _delete("llm_config_overrides", "llm_type", RETIRED_SLOTS)
    for counter in _COUNTERS:
        _delete(counter, "usage", RETIRED_USAGES)
    op.drop_table("jev_observer_agreement_daily")


def downgrade() -> None:
    """Put the observers' counter back, empty; write no switch, slot row or count back."""
    op.create_table(
        "jev_observer_agreement_daily",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day", sa.Date(), nullable=False, comment=_DAY),
        sa.Column("usage", sa.String(length=50), nullable=False, comment=_USAGE),
        sa.Column("verdict", sa.String(length=16), nullable=False, comment=_VERDICT),
        sa.Column("bucket", sa.SmallInteger(), nullable=False, comment=_AGREEMENT_BUCKET),
        sa.Column("proposed", sa.Boolean(), nullable=False, comment=_PROPOSED),
        sa.Column("count", sa.Integer(), nullable=False, comment=_COUNT),
        sa.CheckConstraint(
            "bucket BETWEEN 0 AND 100", name="ck_jev_observer_agreement_daily_bucket"
        ),
        sa.CheckConstraint("count > 0", name="ck_jev_observer_agreement_daily_count"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "day",
            "usage",
            "verdict",
            "bucket",
            "proposed",
            name="uq_jev_observer_agreement_daily_key",
        ),
    )
