"""A pause preserves unfinished work and exact time, never manufacturing a recap."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.domains.focus.policy import FocusTransitionError, prepare_interval, settle_interval

pytestmark = pytest.mark.unit


def test_pause_read_resume_keeps_exact_remaining_time_across_reload_and_clock_change() -> None:
    start = datetime(2026, 10, 25, 0, 50, tzinfo=UTC)
    active = settle_interval(prepare_interval(start, 1800, 86400), "start", start)
    pause = start + timedelta(seconds=100, microseconds=123)
    paused = settle_interval(active, "pause", pause.astimezone(ZoneInfo("Europe/Berlin")))
    assert paused.phase == "paused" and paused.ended_at is None
    assert paused.paused_at == pause and paused.started_at == start
    resume = start + timedelta(hours=2)
    assert settle_interval(paused, "read", resume) == paused
    resumed = settle_interval(paused, "resume", resume.astimezone(ZoneInfo("Europe/Berlin")))
    assert resumed.phase == "active" and resumed.paused_at is None
    assert resumed.deadline_at == resume + timedelta(seconds=1699, microseconds=999877)
    assert resumed.started_at == start
    again = settle_interval(resumed, "pause", resume + timedelta(seconds=1))
    resumed_again = settle_interval(again, "resume", resume + timedelta(minutes=20))
    assert resumed_again.deadline_at == resume + timedelta(
        minutes=20, seconds=1698, microseconds=999877
    )


def test_deadline_wins_over_a_late_pause() -> None:
    now = datetime(2026, 11, 17, tzinfo=UTC)
    active = settle_interval(prepare_interval(now, 60, 3600), "start", now)
    ended = settle_interval(active, "pause", now + timedelta(seconds=60))
    assert ended.phase == "ended" and ended.reason == "deadline" and ended.paused_at is None


@pytest.mark.parametrize("action", ["finish", "stop", "discard"])
def test_paused_work_can_end_or_be_erased(action: str) -> None:
    now = datetime(2026, 11, 17, tzinfo=UTC)
    active = settle_interval(prepare_interval(now, 60, 3600), "start", now)
    paused = settle_interval(active, "pause", now + timedelta(seconds=10))
    settled = settle_interval(paused, action, now + timedelta(seconds=120))
    assert settled.phase == ("discarded" if action == "discard" else "stopped")
    assert settled.paused_at is None


def test_expired_pause_cannot_restart_or_refresh_its_retention() -> None:
    now = datetime(2026, 11, 17, tzinfo=UTC)
    active = settle_interval(prepare_interval(now, 60, 3600), "start", now)
    paused = settle_interval(active, "pause", now + timedelta(seconds=10))
    expired = settle_interval(paused, "read", paused.expires_at)
    assert expired.phase == "discarded" and expired.reason == "pause_expired"
    assert expired.expires_at == paused.expires_at and expired.paused_at is None
    with pytest.raises(FocusTransitionError, match="invalid_state"):
        settle_interval(paused, "resume", paused.expires_at)
