"""Registrar of the operations runs' recovery pass (ADR-408)."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_DEVOPS_RUN_RECOVERY
from src.infrastructure.observability.metrics_devops import (
    devops_recovery_last_pass_timestamp_seconds,
)
from src.infrastructure.scheduler.devops_runs import recover_devops_runs
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for


def register_devops_recovery(scheduler: AsyncIOScheduler) -> None:
    """Register the pass that closes and tells the runs nobody follows, when the feature is on.

    The pass's stamp is exported at zero here, and only here: where the pass is
    registered, « it never ran since boot » is an age DevOpsRecoveryStalled
    reads; where the feature is off, there is no series and nothing to alert on.
    A worker that boots later brings the stamp back to zero for one interval at
    most — the leader's next pass stamps it again, far inside the alert's delay.
    """
    if not getattr(settings, "devops_enabled", False):
        return
    devops_recovery_last_pass_timestamp_seconds.set(0)
    scheduler.add_job(
        recover_devops_runs,
        trigger="interval",
        seconds=settings.devops_recovery_interval_seconds,
        jitter=jitter_seconds_for(seconds=settings.devops_recovery_interval_seconds),
        id=SCHEDULER_JOB_DEVOPS_RUN_RECOVERY,
        name="Operations runs: close and tell the runs nobody follows",
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=30,
    )
