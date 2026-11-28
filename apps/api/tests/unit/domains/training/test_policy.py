"""Behavioral lifecycle oracles for private rehearsal, independent of a model."""

from datetime import UTC, datetime, timedelta

import pytest

from src.domains.training.policy import (
    TransitionRefused,
    prepare,
    reconcile,
    transition,
)

pytestmark = pytest.mark.unit
NOW = datetime(2026, 11, 17, 12, tzinfo=UTC)


def test_pause_and_resume_never_extend_creation_deadline() -> None:
    state = prepare(NOW, retention_seconds=3600)
    original_deadline = state.expires_at
    state = transition(state, "start", NOW + timedelta(minutes=5))
    state = transition(state, "pause", NOW + timedelta(minutes=10))
    state = transition(state, "resume", NOW + timedelta(minutes=55))
    assert state.phase == "practising"
    assert state.started_at == NOW + timedelta(minutes=5)
    assert state.expires_at == original_deadline
    expired = reconcile(state, original_deadline)
    assert expired.phase == "closed" and expired.outcome == "expired"
    assert expired.stopped_at == original_deadline
    with pytest.raises(TransitionRefused, match="training_expired"):
        transition(state, "resume", original_deadline)


def test_review_does_not_reopen_the_actor_or_generate_feedback() -> None:
    state = transition(prepare(NOW, retention_seconds=3600), "start", NOW)
    state = transition(state, "stop", NOW + timedelta(minutes=2))
    assert state.phase == "review" and state.outcome == "stopped"
    for action in ("start", "resume", "pause", "stop"):
        with pytest.raises(TransitionRefused, match="training_transition_refused"):
            transition(state, action, NOW + timedelta(minutes=3))
    closed = transition(state, "close", NOW + timedelta(minutes=4))
    assert closed.phase == "closed" and closed.outcome == "stopped"
    assert closed.stopped_at == state.stopped_at
    assert closed.expires_at == state.expires_at


def test_inherited_prefix_cannot_gain_retention_from_a_new_attempt() -> None:
    deadline = NOW + timedelta(minutes=4)
    child = prepare(NOW, retention_seconds=3600, inherited_expires_at=deadline)
    assert child.expires_at == deadline
    assert reconcile(child, deadline).outcome == "expired"
    with pytest.raises(TransitionRefused, match="training_source_expired"):
        prepare(deadline, retention_seconds=3600, inherited_expires_at=deadline)


def test_reconciliation_is_stable_and_uses_the_deadline_not_cleanup_time() -> None:
    state = prepare(NOW, retention_seconds=3600)
    assert reconcile(state, NOW) is state
    expired = reconcile(state, NOW + timedelta(days=2))
    assert expired.stopped_at == state.expires_at
    assert reconcile(expired, NOW + timedelta(days=3)) is expired


@pytest.mark.parametrize("action", ["pause", "resume", "stop", "close"])
def test_preparation_requires_an_explicit_start(action: str) -> None:
    state = prepare(NOW, retention_seconds=3600)
    with pytest.raises(TransitionRefused, match="training_transition_refused"):
        transition(state, action, NOW)


def test_unknown_command_is_never_an_implicit_start() -> None:
    with pytest.raises(TransitionRefused, match="training_transition_refused"):
        transition(prepare(NOW, retention_seconds=3600), "send_email", NOW)


# -- kept until the person deletes it (owner rule 2026-11-18) ---------------------------


def test_a_kept_rehearsal_never_expires_and_stays_usable() -> None:
    from src.core.retention import KEPT_UNTIL_DELETED

    state = prepare(NOW, retention_seconds=0)
    assert state.expires_at == KEPT_UNTIL_DELETED
    years_later = NOW + timedelta(days=3650)
    assert reconcile(state, years_later) is state
    started = transition(state, "start", years_later)
    assert started.phase == "practising" and started.expires_at == KEPT_UNTIL_DELETED


def test_a_kept_retry_still_dies_with_the_finite_rehearsal_it_inherits() -> None:
    from src.core.retention import KEPT_UNTIL_DELETED

    deadline = NOW + timedelta(hours=2)
    # The inherited words were promised an end: a later retention never extends them.
    assert prepare(NOW, retention_seconds=0, inherited_expires_at=deadline).expires_at == deadline
    kept = prepare(NOW, retention_seconds=0, inherited_expires_at=KEPT_UNTIL_DELETED)
    assert kept.expires_at == KEPT_UNTIL_DELETED
    # And a finite deployment keeps its own promise over a kept parent.
    finite = prepare(NOW, retention_seconds=3600, inherited_expires_at=KEPT_UNTIL_DELETED)
    assert finite.expires_at == NOW + timedelta(hours=1)


def test_a_negative_retention_is_refused() -> None:
    with pytest.raises(ValueError, match="positive_retention_required"):
        prepare(NOW, retention_seconds=-1)
