"""The jobs' agenda, published by the scheduler's leader (ADR-046 amendment 2026-12-04)."""

from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_AGENDA_PUBLISH
from src.infrastructure.scheduler.agenda import publish_agenda
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for


def register_agenda_publication(scheduler: AsyncIOScheduler) -> None:
    """Publish the agenda as soon as this worker's scheduler starts, then on its interval.

    Only the leader's scheduler starts, so only the leader publishes. A worker
    elected late publishes the moment it starts (a first run due at
    registration, no misfire window), so a new leader replaces the last agenda
    within seconds rather than one interval later.

    Args:
        scheduler: The APScheduler instance, every other job registered on it.
    """
    interval = settings.scheduler_agenda_publish_interval_seconds
    scheduler.add_job(
        publish_agenda,
        trigger="interval",
        seconds=interval,
        jitter=jitter_seconds_for(seconds=interval),
        args=[scheduler],
        next_run_time=datetime.now(UTC),
        misfire_grace_time=None,
        coalesce=True,
        id=SCHEDULER_JOB_AGENDA_PUBLISH,
        name="Publish the jobs' agenda for the administration",
        replace_existing=True,
        max_instances=1,
    )
