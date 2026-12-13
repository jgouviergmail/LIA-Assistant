"""The pass that closes and tells the runs nobody follows, as a job (ADR-408).

What an alert can read of it: what waits in the journal, counted from the rows
at each pass, and WHEN a pass last ran to its end — so that a pass that fails,
or stops running, shows as an age that grows rather than as figures that stay
reassuring.
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from src.core.constants import SCHEDULER_JOB_DEVOPS_RUN_RECOVERY
from src.domains.devops.journal import Waiting
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)
from src.infrastructure.observability.metrics_devops import (
    devops_oldest_open_run_seconds,
    devops_recovery_last_pass_timestamp_seconds,
    devops_runs_open,
    devops_runs_untold,
)
from src.infrastructure.scheduler import devops_runs as job

pytestmark = pytest.mark.unit


def _errors() -> float:
    counter = background_job_errors_total.labels(job_name=SCHEDULER_JOB_DEVOPS_RUN_RECOVERY)
    return float(counter._value.get())


def _passes_timed() -> float:
    samples = background_job_duration_seconds.labels(
        job_name=SCHEDULER_JOB_DEVOPS_RUN_RECOVERY
    ).collect()[0]
    return next(sample.value for sample in samples.samples if sample.name.endswith("_count"))


@pytest.fixture
def passes(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A pass whose three steps are stand-ins: what each returns, or raises."""
    world: dict[str, Any] = {
        "closed": 0,
        "told": 0,
        "waiting": Waiting(open=0, oldest_open_seconds=0.0, untold=0),
        "calls": [],
    }

    def step(name: str) -> Any:
        async def run() -> Any:
            world["calls"].append(name)
            value = world[name]
            if isinstance(value, Exception):
                raise value
            return value

        return run

    monkeypatch.setattr(job, "settle_abandoned_runs", step("closed"))
    monkeypatch.setattr(job, "tell_settled_runs", step("told"))
    monkeypatch.setattr(job, "_what_waits", step("waiting"))
    return world


async def test_a_pass_closes_then_tells_then_counts_what_still_waits(
    passes: dict[str, Any],
) -> None:
    passes["waiting"] = Waiting(open=2, oldest_open_seconds=75.5, untold=1)
    before = time.time()

    await job.recover_devops_runs()

    assert passes["calls"] == ["closed", "told", "waiting"], "counted after the pass acted"
    assert devops_runs_open._value.get() == 2
    assert devops_oldest_open_run_seconds._value.get() == 75.5
    assert devops_runs_untold._value.get() == 1
    assert devops_recovery_last_pass_timestamp_seconds._value.get() >= before


async def test_a_quiet_pass_brings_the_figures_back_to_zero(passes: dict[str, Any]) -> None:
    devops_runs_open.set(3)
    devops_runs_untold.set(2)
    devops_oldest_open_run_seconds.set(900)

    await job.recover_devops_runs()

    assert devops_runs_open._value.get() == 0
    assert devops_runs_untold._value.get() == 0
    assert devops_oldest_open_run_seconds._value.get() == 0


@pytest.mark.parametrize("broken", ["closed", "told", "waiting"])
async def test_a_pass_that_breaks_is_counted_never_raised_and_never_stamped(
    passes: dict[str, Any], broken: str
) -> None:
    """The scheduler keeps the job; the stamp keeps its age, which is what an alert reads."""
    devops_recovery_last_pass_timestamp_seconds.set(1_000.0)
    passes[broken] = RuntimeError("a failure nobody foresaw")
    errors = _errors()

    await job.recover_devops_runs()

    assert _errors() == errors + 1
    assert devops_recovery_last_pass_timestamp_seconds._value.get() == 1_000.0


async def test_every_pass_is_timed_whatever_became_of_it(passes: dict[str, Any]) -> None:
    timed = _passes_timed()

    await job.recover_devops_runs()
    passes["closed"] = RuntimeError("a failure nobody foresaw")
    await job.recover_devops_runs()

    assert _passes_timed() == timed + 2
