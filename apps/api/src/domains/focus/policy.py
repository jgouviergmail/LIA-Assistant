"""Pure interval transitions; callers supply the database's post-lock clock."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal

from src.core.retention import lapses_at

Phase = Literal["prepared", "active", "paused", "ended", "stopped", "discarded"]


class FocusTransitionError(ValueError):
    """A command cannot apply to the current interval."""


@dataclass(frozen=True)
class IntervalState:
    """Immutable timing snapshot, without private work content."""

    phase: Phase
    duration_seconds: int
    resume_seconds: int
    expires_at: datetime
    started_at: datetime | None = None
    deadline_at: datetime | None = None
    paused_at: datetime | None = None
    ended_at: datetime | None = None
    reason: str | None = None


def _instant(value: datetime) -> datetime:
    """Reject ambiguous clocks and normalize arithmetic to absolute instants."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone_required")
    return value.astimezone(UTC)


def prepare_interval(now: datetime, duration_seconds: int, resume_seconds: int) -> IntervalState:
    """Prepare without starting, freezing the personal retention window.

    A retention of 0 keeps the session until its owner deletes it: no deadline
    is ever frozen, so nothing discards a preparation or a pause on a clock.
    """
    now = _instant(now)
    if duration_seconds <= 0 or resume_seconds < 0:
        raise ValueError("positive_duration_required")
    return IntervalState(
        phase="prepared",
        duration_seconds=duration_seconds,
        resume_seconds=resume_seconds,
        expires_at=lapses_at(now, resume_seconds),
    )


def _due(state: IntervalState, now: datetime) -> IntervalState:
    """Settle deadlines before interpreting a command that arrived late."""
    if state.phase == "prepared" and now >= state.expires_at:
        return replace(state, phase="discarded", reason="preparation_expired")
    if state.phase == "paused" and now >= state.expires_at:
        return replace(state, phase="discarded", reason="pause_expired", paused_at=None)
    if state.phase == "active" and state.deadline_at is not None and now >= state.deadline_at:
        return replace(state, phase="ended", reason="deadline", ended_at=state.deadline_at)
    return state


def _start(state: IntervalState, now: datetime, deadline: datetime | None) -> IntervalState:
    """Start exactly once, copying a shared deadline when explicitly selected."""
    if state.phase != "prepared":
        raise FocusTransitionError("invalid_state")
    end = _instant(deadline) if deadline else now + timedelta(seconds=state.duration_seconds)
    if end <= now or end > now + timedelta(seconds=state.duration_seconds):
        raise FocusTransitionError("invalid_deadline")
    return replace(
        state,
        phase="active",
        started_at=now,
        deadline_at=end,
        expires_at=lapses_at(end, state.resume_seconds),
    )


def _pause(state: IntervalState, now: datetime) -> IntervalState:
    """Freeze the exact remaining duration; a pause is never a terminal recap."""
    if state.phase == "ended":
        return state
    if state.phase != "active" or state.deadline_at is None:
        raise FocusTransitionError("invalid_state")
    return replace(
        state,
        phase="paused",
        paused_at=now,
        expires_at=lapses_at(now, state.resume_seconds),
    )


def _resume(state: IntervalState, now: datetime) -> IntervalState:
    """Continue the same interval without rounding or restoring spent time."""
    if state.phase != "paused" or state.paused_at is None or state.deadline_at is None:
        raise FocusTransitionError("invalid_state")
    end = now + (_instant(state.deadline_at) - _instant(state.paused_at))
    return replace(
        state,
        phase="active",
        paused_at=None,
        deadline_at=end,
        expires_at=lapses_at(end, state.resume_seconds),
    )


def settle_interval(
    state: IntervalState,
    action: str,
    now: datetime,
    *,
    shared_deadline: datetime | None = None,
) -> IntervalState:
    """Apply an explicit action; a terminal record never gains a later expiry.

    Args:
        state: Previously persisted timing snapshot.
        action: Read, start, pause, resume, finish, stop or discard.
        now: Clock sampled after all authority locks were acquired.
        shared_deadline: Frozen common deadline, only for explicit participation.

    Returns:
        The next timing snapshot.

    Raises:
        FocusTransitionError: The action is invalid for this state.
        ValueError: A supplied clock is not timezone-aware.
    """
    now = _instant(now)
    state = _due(state, now)
    if action == "read":
        return state
    if action == "start":
        return _start(state, now, shared_deadline)
    if action == "pause":
        return _pause(state, now)
    if action == "resume":
        return _resume(state, now)
    if action not in {"finish", "stop", "discard"}:
        raise FocusTransitionError("invalid_action")
    if state.phase not in {"prepared", "active", "paused"}:
        return state
    if action == "discard" or state.phase == "prepared":
        return replace(
            state, phase="discarded", reason="discarded_by_owner", expires_at=now, paused_at=None
        )
    reason = "finished_by_owner" if action == "finish" else "stopped_by_owner"
    return replace(
        state,
        phase="stopped",
        reason=reason,
        paused_at=None,
        ended_at=now,
        expires_at=lapses_at(now, state.resume_seconds),
    )
