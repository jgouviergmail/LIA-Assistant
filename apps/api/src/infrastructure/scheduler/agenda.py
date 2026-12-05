"""The jobs' agenda: what each one runs on, and when it runs next.

ADR-046 amendment 2026-12-04, at the owner's request: the administrators see
when, and how often, the platform's background jobs run.

Every worker registers every job, but only the LEADER's scheduler runs them,
and only it knows when each one runs next: an interval counts from the moment
ITS scheduler started, with the jitter it drew, and a scheduler that never
started (every other worker's) holds no next run at all. So the leader
publishes the agenda where any worker reads it, at once when it starts and then
every ``SCHEDULER_AGENDA_PUBLISH_INTERVAL_SECONDS``. A snapshot outlives
``SCHEDULER_AGENDA_TTL_PUBLICATIONS`` publications: past them nobody writes,
and the administration says so rather than showing a schedule that no longer
holds.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

import structlog
from apscheduler.job import Job
from apscheduler.schedulers.base import BaseScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from pydantic import BaseModel, Field, ValidationError

from src.core.config import settings
from src.core.constants import SCHEDULER_AGENDA_KEY, SCHEDULER_AGENDA_TTL_PUBLICATIONS
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

AgendaTrigger = Literal["interval", "cron", "date", "other"]


class AgendaCron(BaseModel):
    """A cron trigger's fields, each as the expression APScheduler holds (``*`` = every)."""

    year: str = Field(..., description="Year expression.")
    month: str = Field(..., description="Month expression (1-12).")
    day: str = Field(..., description="Day-of-month expression (1-31).")
    week: str = Field(..., description="ISO week expression (1-53).")
    day_of_week: str = Field(..., description="Day-of-week expression (mon-sun or 0-6).")
    hour: str = Field(..., description="Hour expression (0-23).")
    minute: str = Field(..., description="Minute expression (0-59).")
    second: str = Field(..., description="Second expression (0-59).")


class AgendaJob(BaseModel):
    """One job of the agenda: its cadence, and its next run where one is known."""

    id: str = Field(..., description="The job's id, the key of its label.")
    trigger: AgendaTrigger = Field(..., description="The kind of trigger it runs on.")
    interval_seconds: int | None = Field(None, description="An interval job's period, in seconds.")
    jitter_seconds: int | None = Field(
        None, description="The random delay added to each run, in seconds, if any."
    )
    cron: AgendaCron | None = Field(
        None, description="A cron job's fields, in the scheduler's timezone."
    )
    run_at: datetime | None = Field(None, description="A one-off job's instant.")
    next_run_at: datetime | None = Field(
        None,
        description=(
            "When the leader's scheduler runs it next; None for a paused job, or "
            "where the scheduler holding it never started."
        ),
    )


class SchedulerAgenda(BaseModel):
    """The agenda as the leader published it."""

    published_at: datetime = Field(..., description="When the leader wrote this snapshot.")
    timezone: str = Field(..., description="The scheduler's timezone, cron fields read in it.")
    jobs: list[AgendaJob] = Field(..., description="Every registered job, in no promised order.")


def _cadence(trigger: object) -> dict[str, object]:
    """The cadence fields of one trigger; ``other`` for a kind the agenda cannot read."""
    if isinstance(trigger, IntervalTrigger):
        return {
            "trigger": "interval",
            "interval_seconds": int(trigger.interval.total_seconds()),
            "jitter_seconds": trigger.jitter,
        }
    if isinstance(trigger, CronTrigger):
        fields = {field.name: str(field) for field in trigger.fields}
        return {
            "trigger": "cron",
            "cron": AgendaCron.model_validate(fields),
            "jitter_seconds": trigger.jitter,
        }
    if isinstance(trigger, DateTrigger):
        return {"trigger": "date", "run_at": trigger.run_date}
    return {"trigger": "other"}


def _describe(job: Job) -> AgendaJob:
    """One job: its cadence, and the next run its scheduler holds, if any."""
    # A job of a scheduler that never started is « pending » and carries no
    # next run at all; a paused one carries None.
    next_run = getattr(job, "next_run_time", None)
    return AgendaJob.model_validate(
        {"id": job.id, "next_run_at": next_run, **_cadence(job.trigger)}
    )


def _timezone_name(scheduler: BaseScheduler) -> str:
    """The scheduler's timezone, by its IANA key when it has one."""
    timezone = scheduler.timezone
    return str(getattr(timezone, "key", None) or timezone)


def build_agenda(scheduler: BaseScheduler, *, now: datetime) -> SchedulerAgenda:
    """Describe every job the scheduler holds.

    Args:
        scheduler: The scheduler to read; only a started one holds next runs.
        now: The instant the snapshot is taken (timezone-aware).

    Returns:
        The agenda, stamped ``now``.
    """
    return SchedulerAgenda(
        published_at=now,
        timezone=_timezone_name(scheduler),
        jobs=[_describe(job) for job in scheduler.get_jobs()],
    )


async def publish_agenda(scheduler: BaseScheduler) -> None:
    """Write the agenda where every worker reads it — the leader's job.

    Args:
        scheduler: The leader's running scheduler.
    """
    agenda = build_agenda(scheduler, now=datetime.now(UTC))
    redis = await get_redis_cache()
    lifetime = settings.scheduler_agenda_publish_interval_seconds * (
        SCHEDULER_AGENDA_TTL_PUBLICATIONS
    )
    await redis.set(SCHEDULER_AGENDA_KEY, agenda.model_dump_json(), ex=lifetime)
    logger.debug("scheduler_agenda_published", jobs=len(agenda.jobs))


async def read_agenda() -> SchedulerAgenda | None:
    """The agenda the leader last published, or None when there is none to read.

    A snapshot in a shape this release does not read (an earlier release wrote
    it) is no agenda: the next publication replaces it.

    Returns:
        The published agenda, or None.
    """
    redis = await get_redis_cache()
    raw = await redis.get(SCHEDULER_AGENDA_KEY)
    if raw is None:
        return None
    try:
        return SchedulerAgenda.model_validate_json(raw)
    except ValidationError:
        logger.warning("scheduler_agenda_unreadable")
        return None


__all__ = [
    "AgendaCron",
    "AgendaJob",
    "SchedulerAgenda",
    "build_agenda",
    "publish_agenda",
    "read_agenda",
]
