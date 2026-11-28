"""Deterministic time boundaries never infer work completion or extend retention."""

from datetime import UTC, datetime, timedelta

import pytest

pytestmark = pytest.mark.unit


def test_reading_preparation_does_not_start_work() -> None:
    from src.domains.focus.policy import prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    state = prepare_interval(now, duration_seconds=900, resume_seconds=3600)
    assert settle_interval(state, "read", now + timedelta(seconds=10)) == state
    assert state.started_at is None


def test_deadline_wins_over_a_stop_that_acquires_its_lock_late() -> None:
    from src.domains.focus.policy import prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    state = settle_interval(prepare_interval(now, 900, 3600), "start", now)
    deadline = now + timedelta(seconds=state.duration_seconds)
    ended = settle_interval(state, "stop", deadline + timedelta(seconds=5))
    assert (ended.phase, ended.reason, ended.ended_at) == ("ended", "deadline", deadline)
    assert ended.expires_at == deadline + timedelta(seconds=state.resume_seconds)
    assert settle_interval(ended, "stop", deadline + timedelta(days=2)) == ended


@pytest.mark.parametrize(
    "action,reason", [("finish", "finished_by_owner"), ("stop", "stopped_by_owner")]
)
def test_early_end_keeps_its_original_instant(action: str, reason: str) -> None:
    from src.domains.focus.policy import prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    state = settle_interval(prepare_interval(now, 900, 3600), "start", now)
    stopped = settle_interval(state, action, now + timedelta(seconds=60))
    assert (stopped.phase, stopped.reason) == ("stopped", reason)
    assert stopped.expires_at == now + timedelta(seconds=60 + state.resume_seconds)
    assert settle_interval(stopped, action, now + timedelta(days=4)) == stopped


def test_preparation_expires_without_a_work_interval() -> None:
    from src.domains.focus.policy import prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    state = prepare_interval(now, 900, 3600)
    expired = settle_interval(state, "read", state.expires_at)
    assert expired.phase == "discarded"
    assert expired.started_at is None
    assert expired.expires_at == state.expires_at


def test_shared_participation_copies_the_end_instead_of_restarting_time() -> None:
    from src.domains.focus.policy import prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    deadline = now + timedelta(seconds=120)
    state = settle_interval(
        prepare_interval(now, 900, 3600), "start", now, shared_deadline=deadline
    )
    assert state.deadline_at == deadline
    assert state.expires_at == deadline + timedelta(seconds=state.resume_seconds)


def test_terminal_interval_cannot_restart() -> None:
    from src.domains.focus.policy import FocusTransitionError, prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    state = settle_interval(prepare_interval(now, 900, 3600), "discard", now)
    with pytest.raises(FocusTransitionError, match="invalid_state"):
        settle_interval(state, "start", now)


def test_naive_time_is_rejected() -> None:
    from src.domains.focus.policy import prepare_interval

    with pytest.raises(ValueError, match="timezone"):
        prepare_interval(datetime(2026, 11, 16), 900, 3600)


# -- kept until the person deletes it (owner rule 2026-11-18) ---------------------------
# A retention of 0 freezes NO deadline: nothing discards a preparation or a pause,
# nothing removes a finished session. The person deletes; nobody else does.


def test_a_kept_session_never_lapses_through_any_of_its_phases() -> None:
    from src.core.retention import KEPT_UNTIL_DELETED
    from src.domains.focus.policy import prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    prepared = prepare_interval(now, duration_seconds=900, resume_seconds=0)
    assert prepared.expires_at == KEPT_UNTIL_DELETED
    # A preparation left alone for years is still a preparation.
    assert settle_interval(prepared, "read", now + timedelta(days=3650)) == prepared

    active = settle_interval(prepared, "start", now)
    assert active.expires_at == KEPT_UNTIL_DELETED
    paused = settle_interval(active, "pause", now + timedelta(seconds=100))
    assert paused.expires_at == KEPT_UNTIL_DELETED
    # A pause of a year is still a pause, and it resumes with its exact remaining time.
    later = now + timedelta(days=365)
    assert settle_interval(paused, "read", later) == paused
    resumed = settle_interval(paused, "resume", later)
    assert resumed.deadline_at == later + timedelta(seconds=800)
    assert resumed.expires_at == KEPT_UNTIL_DELETED

    ended = settle_interval(resumed, "read", later + timedelta(days=30))
    assert (ended.phase, ended.reason) == ("ended", "deadline")
    assert ended.expires_at == KEPT_UNTIL_DELETED


@pytest.mark.parametrize("action", ["finish", "stop"])
def test_a_kept_session_ended_by_its_owner_stays(action: str) -> None:
    from src.core.retention import KEPT_UNTIL_DELETED
    from src.domains.focus.policy import prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    active = settle_interval(prepare_interval(now, 900, 0), "start", now)
    stopped = settle_interval(active, action, now + timedelta(seconds=60))
    assert stopped.phase == "stopped" and stopped.expires_at == KEPT_UNTIL_DELETED


def test_what_the_person_discards_lapses_at_once_even_when_kept() -> None:
    from src.domains.focus.policy import prepare_interval, settle_interval

    now = datetime(2026, 11, 16, tzinfo=UTC)
    discarded = settle_interval(prepare_interval(now, 900, 0), "discard", now + timedelta(hours=1))
    assert discarded.phase == "discarded"
    assert discarded.expires_at == now + timedelta(hours=1)


def test_a_negative_retention_is_refused() -> None:
    from src.domains.focus.policy import prepare_interval

    with pytest.raises(ValueError, match="positive_duration_required"):
        prepare_interval(datetime(2026, 11, 16, tzinfo=UTC), 900, -1)
