"""Register News jobs before leader election; disabling the capability never disables its debt."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import (
    NEWS_MAINTENANCE_SECONDS,
    NEWS_SWEEP_SECONDS_MIN,
    SCHEDULER_JOB_NEWS_COLLECTION,
    SCHEDULER_JOB_NEWS_MAINTENANCE,
    SCHEDULER_JOB_NEWS_WORK,
)
from src.infrastructure.scheduler.news import run_news_collection, run_news_maintenance
from src.infrastructure.scheduler.news_runs import run_news_jobs
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for


def register_news_jobs(scheduler: AsyncIOScheduler) -> None:
    """Maintenance remains unconditional; external collection reads activation again each tick."""
    scheduler.add_job(
        run_news_maintenance,
        trigger="interval",
        seconds=NEWS_MAINTENANCE_SECONDS,
        jitter=jitter_seconds_for(seconds=NEWS_MAINTENANCE_SECONDS),
        id=SCHEDULER_JOB_NEWS_MAINTENANCE,
        name="News receipt recovery and retention",
        replace_existing=True,
        max_instances=1,
    )
    if settings.news_enabled:
        # Passes overlap: one waits for its own model calls, never for another's, and a
        # tick skipped behind a long call was a WARNING every few seconds (production,
        # 2026-12-26). The claim counts what the running passes hold, so the instance
        # never runs more than ``news_llm_concurrency`` jobs: one per pass at most.
        scheduler.add_job(
            run_news_jobs,
            trigger="interval",
            seconds=NEWS_SWEEP_SECONDS_MIN,
            jitter=jitter_seconds_for(seconds=NEWS_SWEEP_SECONDS_MIN),
            id=SCHEDULER_JOB_NEWS_WORK,
            name="News prepared model work",
            replace_existing=True,
            max_instances=settings.news_llm_concurrency,
        )
        scheduler.add_job(
            run_news_collection,
            trigger="interval",
            seconds=NEWS_SWEEP_SECONDS_MIN,
            jitter=jitter_seconds_for(seconds=NEWS_SWEEP_SECONDS_MIN),
            id=SCHEDULER_JOB_NEWS_COLLECTION,
            name="News source collection",
            replace_existing=True,
            max_instances=1,
        )
