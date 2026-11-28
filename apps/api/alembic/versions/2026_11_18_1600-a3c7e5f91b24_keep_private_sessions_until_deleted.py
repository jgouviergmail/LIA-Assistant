"""Keep Focus sessions and Theatre rehearsals until their owner deletes them.

Revision ID: a3c7e5f91b24
Revises: f2b8d4e6a1c9
Create Date: 2026-11-18 16:00:00.000000

Owner rule (2026-11-18): nothing purges a session or a rehearsal on a clock, the
person deletes. The two retention settings stay for a deployment that promises a
shorter life; ``0`` — now the default — means *kept until deleted*, stored as the
one instant ``src.core.retention.KEPT_UNTIL_DELETED`` in the ``expires_at``
columns, which stay ``NOT NULL`` so every lifetime predicate keeps working.

Two things travel here:

* the ``CHECK`` on ``focus_intervals`` accepted only a positive frozen retention:
  it now accepts ``0``;
* the records alive at the upgrade were created under the previous one-day
  default and would still be erased a day after their creation. On a deployment
  that keeps (its retention variable absent or ``0``) they are lifted: the living
  sessions and their unrevoked coaching proposals, the living rehearsals whose
  whole lineage is still readable, and their checkpoints. A deployment that still
  states a positive retention keeps the promise it made: nothing is lifted.

What already lapsed, was deleted, or lost its words is left to the sweep.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a3c7e5f91b24"
down_revision: str | None = "f2b8d4e6a1c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Frozen copy of ``src.core.retention.KEPT_UNTIL_DELETED`` (a guard test holds them equal):
#: a migration never imports a value the code may move.
_KEPT = datetime(9000, 1, 1, tzinfo=UTC)
#: The one-day retention every record was created under before this revision.
_LEGACY_SECONDS = 86400


def _deployment_keeps(variable: str) -> bool:
    """Whether this deployment keeps records until deleted.

    Args:
        variable: The retention setting's environment variable.

    Returns:
        True when the variable is absent, empty or ``0`` — the code's default.
        A positive value is a promise the deployment still makes; an unreadable
        one is never read as « keep ».
    """
    raw = (os.environ.get(variable) or "").strip()
    if not raw:
        return True
    try:
        return int(raw) == 0
    except ValueError:
        return False


def upgrade() -> None:
    """Accept a retention of 0, then lift the living records where the deployment keeps."""
    bind = op.get_bind()
    op.drop_constraint("ck_focus_duration", "focus_intervals", type_="check")
    op.create_check_constraint(
        "ck_focus_duration", "focus_intervals", "duration_seconds > 0 AND resume_seconds >= 0"
    )
    kept = {"kept": _KEPT}
    if _deployment_keeps("FOCUS_RESUME_SECONDS"):
        bind.execute(
            sa.text(
                "UPDATE focus_intervals SET resume_seconds = 0, expires_at = :kept "
                "WHERE deleted_at IS NULL AND content_encrypted IS NOT NULL "
                "AND expires_at > clock_timestamp()"
            ),
            kept,
        )
        bind.execute(
            sa.text(
                "UPDATE focus_attempts AS payload SET expires_at = :kept "
                "FROM focus_executions AS execution, focus_intervals AS session "
                "WHERE execution.id = payload.id AND execution.revoked_at IS NULL "
                "AND session.id = payload.interval_id AND session.expires_at = :kept "
                "AND payload.expires_at > clock_timestamp() "
                "AND (payload.input_encrypted IS NOT NULL OR payload.result_encrypted IS NOT NULL)"
            ),
            kept,
        )
    if _deployment_keeps("TRAINING_RETENTION_SECONDS"):
        # One statement: every ancestor is judged on the deadline it had BEFORE the lift,
        # so a retry whose inherited words already lapsed is never brought back.
        bind.execute(
            sa.text(
                "UPDATE training_attempts AS attempt SET expires_at = :kept "
                "WHERE attempt.expires_at > clock_timestamp() "
                "AND EXISTS (SELECT 1 FROM training_payloads AS words "
                "            WHERE words.id = attempt.id AND words.user_id = attempt.user_id) "
                "AND NOT EXISTS ("
                "  SELECT 1 FROM training_lineage AS dependency "
                "  LEFT JOIN training_attempts AS ancestor "
                "    ON ancestor.id = dependency.ancestor_id "
                "   AND ancestor.user_id = dependency.user_id "
                "  LEFT JOIN training_payloads AS ancestor_words "
                "    ON ancestor_words.id = ancestor.id "
                "   AND ancestor_words.user_id = ancestor.user_id "
                "  WHERE dependency.descendant_id = attempt.id "
                "    AND dependency.user_id = attempt.user_id "
                "    AND (ancestor.id IS NULL OR ancestor_words.id IS NULL "
                "         OR ancestor.expires_at <= clock_timestamp()))"
            ),
            kept,
        )
        bind.execute(
            sa.text(
                "UPDATE training_checkpoints AS checkpoint SET expires_at = :kept "
                "FROM training_attempts AS attempt "
                "WHERE attempt.id = checkpoint.attempt_id AND attempt.expires_at = :kept "
                "AND checkpoint.expires_at > clock_timestamp()"
            ),
            kept,
        )


def downgrade() -> None:
    """Give every kept record the one-day deadline the previous code can read, from now."""
    bind = op.get_bind()
    # The lifetime is this module's own integer, written into the statement: one
    # parameter bound as both a column value and an interval is two types (ADR-305).
    deadline = f"clock_timestamp() + interval '{_LEGACY_SECONDS} seconds'"
    bind.execute(
        sa.text(
            "UPDATE focus_intervals SET resume_seconds = :legacy, "
            f"expires_at = CASE WHEN expires_at >= :kept THEN {deadline} ELSE expires_at END "
            "WHERE resume_seconds = 0"
        ),
        {"kept": _KEPT, "legacy": _LEGACY_SECONDS},
    )
    for table in ("focus_attempts", "training_attempts", "training_checkpoints"):
        bind.execute(
            sa.text(f"UPDATE {table} SET expires_at = {deadline} WHERE expires_at >= :kept"),
            {"kept": _KEPT},
        )
    op.drop_constraint("ck_focus_duration", "focus_intervals", type_="check")
    op.create_check_constraint(
        "ck_focus_duration", "focus_intervals", "duration_seconds > 0 AND resume_seconds > 0"
    )
