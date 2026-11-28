"""Work duration excludes every pause and survives independent encrypted copies."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.domains.focus.content import (
    advance_content_duration,
    duration_of,
    encrypt_content,
    read_content,
    replace_content,
)
from src.domains.focus.duration import advance_duration, measured_duration
from src.domains.focus.policy import prepare_interval, settle_interval
from src.domains.focus.schemas import PrivateContent, SessionView

pytestmark = pytest.mark.unit


def test_multiple_pauses_and_finishing_while_paused_count_only_active_seconds() -> None:
    now = datetime(2026, 11, 17, 12, tzinfo=UTC)
    state = prepare_interval(now, 1500, 86400)
    clock = advance_duration(None, None, state)
    for action, offset in (
        ("start", 0),
        ("pause", 300.25),
        ("resume", 3600),
        ("pause", 3720.5),
        ("finish", 7200),
    ):
        after = settle_interval(state, action, now + timedelta(seconds=offset))
        clock = advance_duration(clock, state, after)
        state = after
    assert clock is not None and clock.running_since is None
    assert measured_duration(clock).elapsed_seconds == 420.75
    assert measured_duration(clock).planned_seconds == 1500


def test_late_shared_start_counts_only_the_part_the_person_actually_worked() -> None:
    now = datetime(2026, 11, 17, 12, tzinfo=UTC)
    prepared = prepare_interval(now, 1500, 86400)
    active = settle_interval(prepared, "start", now, shared_deadline=now + timedelta(seconds=600))
    clock = advance_duration(None, prepared, active)
    assert clock is not None
    assert (
        measured_duration(clock, now + timedelta(seconds=100), active.deadline_at).elapsed_seconds
        == 100
    )
    ended = settle_interval(active, "read", now + timedelta(hours=1))
    settled = advance_duration(clock, active, ended)
    assert settled is not None and settled.elapsed_seconds == 600
    assert settled.planned_seconds == 1500
    assert advance_duration(settled, ended, ended) == settled


def test_kept_duration_survives_word_edits_and_cannot_be_forged_by_the_client() -> None:
    now = datetime(2026, 11, 17, 12, tzinfo=UTC)
    identity = uuid4()
    words = PrivateContent(intention="Work")
    encrypted = encrypt_content(words, SessionView(id=identity, title=words.intention))
    assert duration_of(encrypted) is None
    state = prepare_interval(now, 1500, 86400)
    encrypted = advance_content_duration(encrypted, None, state)
    for action, offset in (("start", 0), ("finish", 90)):
        after = settle_interval(state, action, now + timedelta(seconds=offset))
        encrypted = advance_content_duration(encrypted, state, after)
        state = after
    updated = replace_content(encrypted, identity, PrivateContent(intention="Work", recap="Done"))
    assert read_content(updated).recap == "Done"
    duration = duration_of(updated)
    assert duration is not None and duration.elapsed_seconds == 90
    assert duration == duration_of(encrypted)
    with pytest.raises(ValidationError):
        PrivateContent.model_validate(
            {"duration": {"planned_seconds": 1500, "elapsed_seconds": 1500}}
        )


def test_missing_legacy_measurement_is_never_invented_after_resume() -> None:
    now = datetime(2026, 11, 17, 12, tzinfo=UTC)
    active = settle_interval(prepare_interval(now, 1500, 86400), "start", now)
    paused = settle_interval(active, "pause", now + timedelta(seconds=100))
    assert advance_duration(None, active, paused) is None
    resumed = settle_interval(paused, "resume", now + timedelta(hours=1))
    assert advance_duration(None, paused, resumed) is None
