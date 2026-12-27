"""How long a resident rests, and when it wakes (spec 2026-12-22, « The session », « The wake »).

Pure rules, read by the rest gesture (what it tells the resident), by the session (what it
writes) and by nothing else:

- a rest the resident asked for is held between the two bounds the charter publishes;
- a session that ended without one rests the minimum, doubled for each session failed in a
  row, up to the maximum — a rest nothing that arrives shortens;
- the wake is an ABSOLUTE instant: a rest that crosses a clock change lasts what it says
  (ADR-318).

« Due » is not decided here: it has one statement, in SQL (``repository._due``), and
whatever brings a wake forward writes ``next_wake_at``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Final

from src.domains.resident.vocabulary import SessionEnd

#: The ends of a session its model did not carry through: each lengthens the next rest.
_FAILED: Final = frozenset(
    {SessionEnd.FAILED, SessionEnd.REFUSED, SessionEnd.TRUNCATED, SessionEnd.NO_GESTURE}
)
#: The ends of a session that acted to its end: what failed before them is forgotten.
_CARRIED_THROUGH: Final = frozenset({SessionEnd.RESTED, SessionEnd.STEP_CAP})


def held_rest(
    asked_seconds: int | None, failures_in_a_row: int, *, minimum: int, maximum: int
) -> int:
    """The rest that is held.

    Args:
        asked_seconds: What the resident asked for; None when its session ended without
            a rest.
        failures_in_a_row: Sessions failed in a row, the one that just ended included.
            Read only when no rest was asked: a session that rested ended well.
        minimum: The shortest rest (seconds).
        maximum: The longest rest (seconds).

    Returns:
        The rest asked, brought back between the bounds; or, when none was asked, the
        minimum doubled once per failure, never above the maximum.
    """
    if asked_seconds is not None:
        return max(minimum, min(asked_seconds, maximum))
    rest = minimum
    for _ in range(failures_in_a_row):
        if rest >= maximum:
            break
        rest *= 2
    return max(minimum, min(rest, maximum))


def next_wake(now: datetime, rest_seconds: int) -> datetime:
    """The instant a rest ends.

    Args:
        now: The instant the rest starts (aware).
        rest_seconds: How long it lasts.

    Returns:
        The wake, in UTC: counted on absolute instants, whatever zone ``now`` is said in.

    Raises:
        ValueError: ``now`` carries no zone.
    """
    if now.tzinfo is None:
        raise ValueError("A rest starts at an aware instant")
    return now.astimezone(UTC) + timedelta(seconds=rest_seconds)


def failures_after(ending: SessionEnd, failures_in_a_row: int) -> int:
    """The count of sessions failed in a row, once one more has ended.

    Args:
        ending: How the session ended.
        failures_in_a_row: The count before it.

    Returns:
        Zero after a session that acted to its end, one more after one its model did not
        carry through, the same after one ended from outside (a ceiling, a stop, a worker
        that went away): that says nothing of the model.
    """
    if ending in _CARRIED_THROUGH:
        return 0
    if ending in _FAILED:
        return failures_in_a_row + 1
    return failures_in_a_row
