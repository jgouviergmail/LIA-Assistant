"""Registering the operations runs' recovery pass (ADR-408).

Where the feature is on, the pass is a job of the scheduler — and its stamp
exists from that moment, at zero: a pass that never ran since boot is then an
age an alert reads, not a series that is simply missing.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_DEVOPS_RUN_RECOVERY
from src.infrastructure.observability.metrics_devops import (
    devops_recovery_last_pass_timestamp_seconds,
)
from src.infrastructure.scheduler.devops_runs import recover_devops_runs
from src.infrastructure.startup.scheduler_devops import register_devops_recovery

pytestmark = pytest.mark.unit


class _Scheduler:
    def __init__(self) -> None:
        self.jobs: list[tuple[Any, dict[str, Any]]] = []

    def add_job(self, func: Any, **options: Any) -> None:
        self.jobs.append((func, options))


def test_where_operations_are_on_the_pass_is_a_job_and_its_stamp_exists_at_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "devops_enabled", True)
    devops_recovery_last_pass_timestamp_seconds.set(1_765_000_000.0)
    scheduler = _Scheduler()

    register_devops_recovery(scheduler)  # type: ignore[arg-type]

    ((func, options),) = scheduler.jobs
    assert func is recover_devops_runs
    assert options["id"] == SCHEDULER_JOB_DEVOPS_RUN_RECOVERY and options["replace_existing"]
    assert options["seconds"] == settings.devops_recovery_interval_seconds
    assert options["max_instances"] == 1 and options["jitter"] is not None
    assert devops_recovery_last_pass_timestamp_seconds._value.get() == 0


def test_where_operations_are_off_there_is_no_job_and_the_stamp_is_left_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "devops_enabled", False)
    devops_recovery_last_pass_timestamp_seconds.set(1_765_000_000.0)
    scheduler = _Scheduler()

    register_devops_recovery(scheduler)  # type: ignore[arg-type]

    assert scheduler.jobs == []
    assert devops_recovery_last_pass_timestamp_seconds._value.get() == 1_765_000_000.0
