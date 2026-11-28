"""Startup step: the Media section's sweeps (2026-11-26, lot I).

A separate module because ``schedulers.py`` is frozen at its audited size; the
startup step stays the single ORDERING point and calls
:func:`register_media_jobs`. The jobs exist only where the deployment ships the
section (``MEDIA_ENABLED``); the operator's switch is read by each sweep at every
tick, never here. Each carries a jitter proportional to its period (ADR-254) and
runs on the leader alone, one at a time. A guide refresh also holds a claim on
its source, so a second worker that refreshes a guide at a read never duplicates
the work; an airing alert is claimed on its row, so two ticks never tell it twice.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import (
    MEDIA_AIRING_ALERTS_MISFIRE_GRACE_SECONDS,
    SCHEDULER_JOB_MEDIA_AIRING_ALERTS,
    SCHEDULER_JOB_MEDIA_TV_SWEEP,
)
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for

logger = structlog.get_logger(__name__)


def register_media_jobs(scheduler: AsyncIOScheduler) -> None:
    """Register the TV guide sweep and the airing alert on ``scheduler``.

    Args:
        scheduler: The application scheduler, before the leader elector starts.
    """
    if not settings.media_enabled:
        return

    from src.domains.media.tv_ingestion import run_media_tv_sweep

    interval = settings.media_tv_sweep_interval_minutes
    scheduler.add_job(
        run_media_tv_sweep,
        trigger="interval",
        minutes=interval,
        jitter=jitter_seconds_for(minutes=interval),
        id=SCHEDULER_JOB_MEDIA_TV_SWEEP,
        name="Media TV guide sweep",
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    logger.info("media_tv_sweep_scheduled", interval_minutes=interval)

    from src.infrastructure.scheduler.media_airing_alerts_runs import (
        run_media_airing_alerts_sweep,
    )

    alerts = settings.media_airing_alerts_sweep_interval_minutes
    scheduler.add_job(
        run_media_airing_alerts_sweep,
        trigger="interval",
        minutes=alerts,
        jitter=jitter_seconds_for(minutes=alerts),
        id=SCHEDULER_JOB_MEDIA_AIRING_ALERTS,
        name="Media airing alerts",
        replace_existing=True,
        max_instances=1,
        # The alert reads the same grace to know its last look of a person's day.
        misfire_grace_time=MEDIA_AIRING_ALERTS_MISFIRE_GRACE_SECONDS,
    )
    logger.info("media_airing_alerts_scheduled", interval_minutes=alerts)
