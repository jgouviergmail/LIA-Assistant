"""Native usage recovery is independent of any particular paid feature."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.constants import USAGE_BATCH_RECOVERY_JOB_ID, USAGE_BATCH_RECOVERY_SECONDS
from src.infrastructure.scheduler.usage_batch_recovery import recover_received_usage
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for


def register_usage_batch_recovery(scheduler: AsyncIOScheduler) -> None:
    """Register before election, so only the leader initiates bounded recovery sweeps."""
    scheduler.add_job(
        recover_received_usage,
        trigger="interval",
        seconds=USAGE_BATCH_RECOVERY_SECONDS,
        jitter=jitter_seconds_for(seconds=USAGE_BATCH_RECOVERY_SECONDS),
        id=USAGE_BATCH_RECOVERY_JOB_ID,
        name="Recover received usage batches",
        replace_existing=True,
        max_instances=1,
    )
