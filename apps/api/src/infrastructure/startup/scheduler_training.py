"""Keep rehearsal retention running after an operator withdraws new acts."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.constants import TRAINING_CLEANUP_JOB_ID, TRAINING_CLEANUP_SECONDS
from src.infrastructure.scheduler.training_cleanup import cleanup_training
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for


def register_training_cleanup(scheduler: AsyncIOScheduler) -> None:
    """Register one bounded leader job before election, with native interval jitter."""
    scheduler.add_job(
        cleanup_training,
        trigger="interval",
        seconds=TRAINING_CLEANUP_SECONDS,
        jitter=jitter_seconds_for(seconds=TRAINING_CLEANUP_SECONDS),
        id=TRAINING_CLEANUP_JOB_ID,
        name="Erase expired private rehearsal content",
        replace_existing=True,
        max_instances=1,
    )
