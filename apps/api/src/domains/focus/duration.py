"""Private active-time accounting, independent of the wall time spent on pause."""

from datetime import UTC, datetime

from pydantic import Field

from src.domains.focus.policy import IntervalState
from src.domains.focus.schemas import DurationView


class DurationClock(DurationView):
    """Settled active seconds and the start of the current active segment."""

    running_since: datetime | None = Field(default=None, description="Current active segment start")


def measured_duration(
    clock: DurationClock, now: datetime | None = None, deadline: datetime | None = None
) -> DurationView:
    """Read active time without mutating a clock or extending its deadline."""
    elapsed = clock.elapsed_seconds
    if clock.running_since is not None and now is not None:
        end = (
            min(now.astimezone(UTC), deadline.astimezone(UTC)) if deadline else now.astimezone(UTC)
        )
        elapsed += max(0, (end - clock.running_since.astimezone(UTC)).total_seconds())
    return DurationView(
        planned_seconds=clock.planned_seconds,
        elapsed_seconds=min(clock.planned_seconds, elapsed),
    )


def advance_duration(
    clock: DurationClock | None, before: IntervalState | None, after: IntervalState
) -> DurationClock | None:
    """Bank each active segment once; missing historical measurements stay unknown.

    Args:
        clock: Previously encrypted accounting, or no historical measurement.
        before: Timing before the atomic transition; None for initial preparation.
        after: Timing produced by the native interval policy.

    Returns:
        Accounting for the new state, or None when its earlier work is unknown.
    """
    if before is None or before.phase == "prepared":
        return DurationClock(
            planned_seconds=after.duration_seconds,
            elapsed_seconds=0,
            running_since=after.started_at if after.phase == "active" else None,
        )
    if clock is None or before.phase == after.phase:
        return clock
    if after.phase == "active":
        assert before.deadline_at and before.paused_at and after.deadline_at
        remaining = before.deadline_at.astimezone(UTC) - before.paused_at.astimezone(UTC)
        return clock.model_copy(
            update={"running_since": after.deadline_at.astimezone(UTC) - remaining}
        )
    if before.phase == "active":
        end = after.paused_at or after.ended_at
        measured = measured_duration(clock, end, before.deadline_at)
        return DurationClock(**measured.model_dump())
    return clock
