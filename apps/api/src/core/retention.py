"""« Kept until the person deletes it »: one named instant for every private record.

Focus sessions and Theatre rehearsals are no longer purged on a clock (owner
rule 2026-11-18): the person deletes, nobody else does. A deployment may still
promise a shorter life through its retention setting, so both behaviours share
ONE vocabulary, and this module is its only door:

- a retention of ``0`` seconds means *kept*; a positive one is a deadline;
- a record's ``expires_at`` column stays ``NOT NULL``. *Kept* is the single
  instant :data:`KEPT_UNTIL_DELETED`, so every SQL lifetime predicate
  (``expires_at > now``, ``expires_at <= now``) and every ``min()`` of two
  deadlines keeps working unchanged, and a sweep never matches a kept row;
- a client never reads that instant: :func:`published_deadline` answers ``None``.

The instant is deliberately far from ``datetime.max``: a deadline is converted
to a timezone and added to, and neither may overflow.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Final

#: The deadline of a record nobody but its owner removes.
KEPT_UNTIL_DELETED: Final = datetime(9000, 1, 1, tzinfo=UTC)


def lapses_at(anchor: datetime, retention_seconds: int) -> datetime:
    """When a record anchored at ``anchor`` lapses under a retention.

    Args:
        anchor: The timezone-aware instant the retention counts from.
        retention_seconds: ``0`` to keep until deleted, else a lifetime in seconds.

    Returns:
        :data:`KEPT_UNTIL_DELETED` for ``0``, else ``anchor`` plus the lifetime.

    Raises:
        ValueError: The retention is negative.
    """
    if retention_seconds < 0:
        raise ValueError("retention_must_not_be_negative")
    if retention_seconds == 0:
        return KEPT_UNTIL_DELETED
    return anchor + timedelta(seconds=retention_seconds)


def is_kept(expires_at: datetime) -> bool:
    """Whether a stored deadline is the *kept until deleted* instant."""
    return expires_at >= KEPT_UNTIL_DELETED


def published_deadline(expires_at: datetime) -> datetime | None:
    """A stored deadline as a client reads it: none for a kept record."""
    return None if is_kept(expires_at) else expires_at
