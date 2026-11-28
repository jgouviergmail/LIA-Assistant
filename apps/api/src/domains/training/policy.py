"""Pure rehearsal transitions; callers supply the database clock after locking."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Literal

from src.core.retention import lapses_at

Phase = Literal["preparing", "practising", "paused", "review", "closed"]
Outcome = Literal["stopped", "expired"]
Action = Literal["start", "pause", "resume", "stop", "close"]


class TransitionRefused(ValueError):
    """A closed code describing a refused transition, without personal words."""


@dataclass(frozen=True)
class AttemptState:
    """Content-free state; expiry is immutable across every transition."""

    phase: Phase
    created_at: datetime
    expires_at: datetime
    started_at: datetime | None = None
    stopped_at: datetime | None = None
    outcome: Outcome | None = None


def _instant(value: datetime) -> datetime:
    """Reject wall clocks without a zone and normalize elapsed-time arithmetic."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone_required")
    return value.astimezone(UTC)


def prepare(
    now: datetime, *, retention_seconds: int, inherited_expires_at: datetime | None = None
) -> AttemptState:
    """Freeze creation-based retention, bounded by the earliest inherited source.

    Args:
        now: Current database instant after acquiring ownership locks.
        retention_seconds: Configured lifetime copied once at creation; 0 keeps
            the rehearsal until its owner deletes it.
        inherited_expires_at: Earliest deadline of an explicitly reused prefix.

    Returns:
        An editable preparation with no started producer.

    Raises:
        TransitionRefused: The inherited evidence has already expired.
        ValueError: A duration or timezone is invalid.
    """
    now = _instant(now)
    if retention_seconds < 0:
        raise ValueError("positive_retention_required")
    deadline = lapses_at(now, retention_seconds)
    if inherited_expires_at is not None:
        deadline = min(deadline, _instant(inherited_expires_at))
        if deadline <= now:
            raise TransitionRefused("training_source_expired")
    return AttemptState(phase="preparing", created_at=now, expires_at=deadline)


def reconcile(state: AttemptState, now: datetime) -> AttemptState:
    """Close expired work at its original deadline, independent of sweep delay."""
    if _instant(now) < state.expires_at or state.outcome == "expired":
        return state
    return replace(
        state, phase="closed", outcome="expired", stopped_at=state.stopped_at or state.expires_at
    )


def transition(state: AttemptState, action: str, now: datetime) -> AttemptState:
    """Apply a free personal control; this function never authorizes model dispatch.

    Args:
        state: Current immutable state, read under the native owner fence.
        action: Explicit command; unknown names are refused.
        now: Post-lock database instant.

    Returns:
        The next state with the same creation instant and deadline.

    Raises:
        TransitionRefused: Expired work or a command illegal in this phase.
    """
    now = _instant(now)
    if now >= state.expires_at:
        raise TransitionRefused("training_expired")
    if action == "start" and state.phase == "preparing":
        return replace(state, phase="practising", started_at=now)
    if action == "pause" and state.phase == "practising":
        return replace(state, phase="paused")
    if action == "resume" and state.phase == "paused":
        return replace(state, phase="practising")
    if action == "stop" and state.phase in {"practising", "paused"}:
        return replace(state, phase="review", outcome="stopped", stopped_at=now)
    if action == "close" and state.phase == "review":
        return replace(state, phase="closed")
    raise TransitionRefused("training_transition_refused")
