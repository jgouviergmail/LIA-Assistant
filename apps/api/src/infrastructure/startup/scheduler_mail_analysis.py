"""Startup step: the inbox analysis' sweep (2026-11-24).

A separate module because ``schedulers.py`` is frozen at its audited size; the startup step stays
the single ORDERING point and calls :func:`register_mail_analysis_jobs`. The job exists only where
the deployment ships the analysis (``MAIL_ANALYSIS_ENABLED``); the operator's switch is read by
the sweep at every tick and before every person, never here. It carries a jitter proportional to
its period (ADR-254) and runs on the leader alone, one at a time: a mail two runs meet is claimed
once (``mail_analysis_items``, an owner token per run), and the read of a mailbox too.
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_MAIL_ANALYSIS_SWEEP
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for

logger = structlog.get_logger(__name__)


def register_mail_analysis_jobs(scheduler: AsyncIOScheduler) -> None:
    """Register the inbox analysis' sweep on ``scheduler``.

    Args:
        scheduler: The application scheduler, before the leader elector starts.
    """
    if not settings.mail_analysis_enabled:
        return

    from src.infrastructure.scheduler.mail_analysis_runs import run_mail_analysis_sweep

    interval = settings.mail_analysis_sweep_interval_minutes
    scheduler.add_job(
        run_mail_analysis_sweep,
        trigger="interval",
        minutes=interval,
        jitter=jitter_seconds_for(minutes=interval),
        id=SCHEDULER_JOB_MAIL_ANALYSIS_SWEEP,
        name="Inbox analysis sweep",
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=interval * 60,
    )
    logger.info("mail_analysis_sweep_scheduled", interval_minutes=interval)
