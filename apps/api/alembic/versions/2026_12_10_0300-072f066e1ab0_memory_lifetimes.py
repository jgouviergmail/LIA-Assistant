"""A memory lasts or passes: the account's count of days, and the mark of a faded fact (ADR-415).

Revision ID: 072f066e1ab0
Revises: 468adb777f3f
Create Date: 2026-12-10 03:00:00.000000

A memory has two lifetimes. A pinned one lasts; an unpinned one is a passing fact that
fades once nothing recalled it for the number of days its owner chose:

- ``users.memory_passing_retention_days`` is that count, the person's own setting
  (180 by default), held between 1 and 36 500 by a CHECK: the nightly statement turns
  it into an interval, and a value below 1 would fade every passing fact at once;
- ``memories.forgotten`` marks a fact that faded. It leaves the active set like a
  retired one (``invalidated_at``) but stays restorable by its owner while the trail
  keeps it; the mark is what tells it from a fact a correction retired.

A directive is always pinned (ADR-415): the upgrade pins the active directives a
person may have unpinned since the pin became their only protection (ADR-405). No
other row is touched: the unpinned facts an account already holds are not pinned
(owner decision of 2026-12-10), they simply start being counted.

The new decision usage (``JEV_MEMORY_PIN_*``) needs no row: a missing switch reads as
off, missing thresholds as their declared default, a missing slot as its default.

The downgrade drops both columns and keeps the pins: the rows the upgrade pinned
cannot be told apart from those already pinned (precedent: ``77a522764a21``). A fact
that had faded stays out of the active set, as a retired one. It also removes what
the former code cannot read: the usage's rows (``Enum(native_enum=False)`` raises
``LookupError`` on an undeclared member on every unfiltered read of
``system_settings``) and its slot's configuration.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "072f066e1ab0"
down_revision: str | None = "468adb777f3f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen at this revision: the ORM columns carry the same comments and bounds.
_DAYS_DEFAULT = 180
_DAYS_COMMENT = (
    "Days without a recall after which a passing (unpinned) fact fades; the person's own setting."
)
_DAYS_CHECK = "ck_users_memory_passing_retention_days"
_FORGOTTEN_COMMENT = (
    "Left the active set because nothing recalled it in time; restorable while the trail keeps it."
)
_FORGET_THE_USAGE = sa.text(
    "DELETE FROM system_settings "
    "WHERE key IN ('JEV_MEMORY_PIN_ENABLED', 'JEV_MEMORY_PIN_THRESHOLDS')"
)
_FORGET_THE_SLOT = sa.text("DELETE FROM llm_config_overrides WHERE llm_type = 'jev_memory_pin'")


def upgrade() -> None:
    """Add the count of days and the mark of a faded fact, then pin every active directive."""
    op.add_column(
        "users",
        sa.Column(
            "memory_passing_retention_days",
            sa.Integer(),
            nullable=False,
            server_default=str(_DAYS_DEFAULT),
            comment=_DAYS_COMMENT,
        ),
    )
    op.create_check_constraint(
        _DAYS_CHECK, "users", "memory_passing_retention_days BETWEEN 1 AND 36500"
    )
    op.add_column(
        "memories",
        sa.Column(
            "forgotten",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment=_FORGOTTEN_COMMENT,
        ),
    )
    op.execute(
        sa.text(
            "UPDATE memories SET pinned = true "
            "WHERE category = 'procedural' AND invalidated_at IS NULL AND pinned = false"
        )
    )


def downgrade() -> None:
    """Drop both columns, keep the pins, and remove what the former code cannot read."""
    op.drop_column("memories", "forgotten")
    op.drop_constraint(_DAYS_CHECK, "users", type_="check")
    op.drop_column("users", "memory_passing_retention_days")
    op.execute(_FORGET_THE_USAGE)
    op.execute(_FORGET_THE_SLOT)
