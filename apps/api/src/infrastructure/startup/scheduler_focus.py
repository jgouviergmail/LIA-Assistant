"""Retention runs independently of Focus's new-act switches."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.constants import FOCUS_CLEANUP_JOB_ID, FOCUS_CLEANUP_SECONDS
from src.infrastructure.scheduler.focus_cleanup import cleanup_focus
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for


def register_focus_cleanup(scheduler: AsyncIOScheduler) -> None:
    """Install one bounded, jittered leader job before leader election starts."""
    scheduler.add_job(
        cleanup_focus,
        trigger="interval",
        seconds=FOCUS_CLEANUP_SECONDS,
        jitter=jitter_seconds_for(seconds=FOCUS_CLEANUP_SECONDS),
        id=FOCUS_CLEANUP_JOB_ID,
        name="Erase expired private focus content",
        replace_existing=True,
        max_instances=1,
    )
