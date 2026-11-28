"""Startup step: the weather alerts' sweep (2026-11-20).

A separate module because ``schedulers.py`` is frozen at its audited size; the
startup step stays the single ORDERING point and calls
:func:`register_weather_alerts_jobs`. The job exists only where the deployment
ships the alerts (``WEATHER_ALERTS_ENABLED``); the operator's switch is read by
the sweep at every tick, never here. It carries a jitter proportional to its
period (ADR-254) and runs on the leader alone, one at a time: a fact two passes
meet is claimed once (``weather_alert_firings``, unique per person and fact).
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_WEATHER_ALERTS_SWEEP
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for

logger = structlog.get_logger(__name__)


def register_weather_alerts_jobs(scheduler: AsyncIOScheduler) -> None:
    """Register the weather alerts sweep on ``scheduler``.

    Args:
        scheduler: The application scheduler, before the leader elector starts.
    """
    if not settings.weather_alerts_enabled:
        return

    from src.infrastructure.scheduler.weather_alerts_runs import run_weather_alerts_sweep

    interval = settings.weather_alerts_sweep_interval_minutes
    scheduler.add_job(
        run_weather_alerts_sweep,
        trigger="interval",
        minutes=interval,
        jitter=jitter_seconds_for(minutes=interval),
        id=SCHEDULER_JOB_WEATHER_ALERTS_SWEEP,
        name="Weather alerts sweep",
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    logger.info("weather_alerts_sweep_scheduled", interval_minutes=interval)
