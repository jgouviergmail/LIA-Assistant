"""Startup step: the sweep of the lived-in accounts (spec 2026-12-22, « The wake »).

A separate module because ``schedulers.py`` is frozen at its audited size; the startup step
stays the single ORDERING point and calls :func:`register_resident_jobs`. The job exists only
where the deployment ships lived-in accounts (``RESIDENT_ENABLED``); the operator's switch is
read by the sweep at every tick, never here. It carries a jitter proportional to its period
(ADR-254) and runs on the leader alone, one at a time: the sessions it starts live in tasks
of their own.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_RESIDENT_SWEEP
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for

logger = structlog.get_logger(__name__)


def register_resident_jobs(scheduler: AsyncIOScheduler) -> None:
    """Register the sweep of the lived-in accounts on ``scheduler``.

    Args:
        scheduler: The application scheduler, before the leader elector starts.
    """
    if not settings.resident_enabled:
        return

    from src.infrastructure.scheduler.resident_sweep import run_resident_sweep

    interval = settings.resident_sweep_interval_seconds
    scheduler.add_job(
        run_resident_sweep,
        trigger="interval",
        seconds=interval,
        jitter=jitter_seconds_for(seconds=interval),
        id=SCHEDULER_JOB_RESIDENT_SWEEP,
        name="Lived-in accounts sweep",
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=interval,
    )
    logger.info("resident_sweep_scheduled", interval_seconds=interval)
