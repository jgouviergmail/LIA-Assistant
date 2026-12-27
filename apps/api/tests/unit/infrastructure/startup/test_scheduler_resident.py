"""The sweep of the lived-in accounts is scheduled where the deployment ships them, and only there."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_RESIDENT_SWEEP
from src.infrastructure.scheduler.resident_sweep import run_resident_sweep
from src.infrastructure.startup.scheduler_resident import register_resident_jobs

pytestmark = pytest.mark.unit


def test_a_deployment_without_lived_in_accounts_schedules_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "resident_enabled", False)
    scheduler = MagicMock()

    register_resident_jobs(scheduler)

    scheduler.add_job.assert_not_called()


def test_the_sweep_runs_at_the_settings_pace_one_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "resident_enabled", True)
    period = settings.resident_sweep_interval_seconds + 7
    monkeypatch.setattr(settings, "resident_sweep_interval_seconds", period)
    scheduler = MagicMock()

    register_resident_jobs(scheduler)

    job, registration = scheduler.add_job.call_args.args, scheduler.add_job.call_args.kwargs
    assert job == (run_resident_sweep,)
    assert (registration["trigger"], registration["seconds"]) == ("interval", period)
    # Spread, and never as long as the period: two ticks neither meet nor invert.
    assert 0 < registration["jitter"] < period
    assert registration["id"] == SCHEDULER_JOB_RESIDENT_SWEEP
    assert registration["max_instances"] == 1 and registration["replace_existing"] is True
