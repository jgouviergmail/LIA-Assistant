"""The sweep of LIA's own mailbox is scheduled where the deployment ships it, and only there."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_LIA_MAILBOX_SWEEP
from src.infrastructure.scheduler.lia_mailbox_sweep import run_lia_mailbox_sweep
from src.infrastructure.startup.scheduler_lia_mailbox import register_lia_mailbox_jobs

pytestmark = pytest.mark.unit


def test_a_deployment_that_does_not_ship_the_mailbox_schedules_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "lia_mailbox_enabled", False)
    scheduler = MagicMock()

    register_lia_mailbox_jobs(scheduler)

    scheduler.add_job.assert_not_called()


def test_the_sweep_runs_at_the_settings_pace_one_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "lia_mailbox_enabled", True)
    period = settings.lia_mailbox_sweep_interval_seconds + 7
    monkeypatch.setattr(settings, "lia_mailbox_sweep_interval_seconds", period)
    scheduler = MagicMock()

    register_lia_mailbox_jobs(scheduler)

    job, registration = scheduler.add_job.call_args.args, scheduler.add_job.call_args.kwargs
    assert job == (run_lia_mailbox_sweep,)
    assert (registration["trigger"], registration["seconds"]) == ("interval", period)
    # Spread, and never as long as the period: two runs neither meet nor invert.
    assert 0 < registration["jitter"] < period
    assert registration["id"] == SCHEDULER_JOB_LIA_MAILBOX_SWEEP
    assert registration["max_instances"] == 1 and registration["replace_existing"] is True
