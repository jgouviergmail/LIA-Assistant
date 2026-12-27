"""Startup step: the sweep of LIA's own mailbox (spec 2026-12-23).

A separate module because ``schedulers.py`` is frozen at its audited size; the startup step
stays the single ORDERING point and calls :func:`register_lia_mailbox_jobs`. The job exists
only where the deployment ships the mailbox (``LIA_MAILBOX_ENABLED``); the operator's switch
is read by the sweep at every pass and before every mailbox, never here. It carries a
jitter proportional to its period (ADR-254) and runs on the leader alone, one at a time:
an e-mail two passes meet is recorded once (``lia_mailbox_messages``, unique per mailbox).
"""

from __future__ import annotations

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_LIA_MAILBOX_SWEEP
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for

logger = structlog.get_logger(__name__)


def register_lia_mailbox_jobs(scheduler: AsyncIOScheduler) -> None:
    """Register the sweep of LIA's own mailbox on ``scheduler``.

    Args:
        scheduler: The application scheduler, before the leader elector starts.
    """
    if not settings.lia_mailbox_enabled:
        return

    from src.infrastructure.scheduler.lia_mailbox_sweep import run_lia_mailbox_sweep

    interval = settings.lia_mailbox_sweep_interval_seconds
    scheduler.add_job(
        run_lia_mailbox_sweep,
        trigger="interval",
        seconds=interval,
        jitter=jitter_seconds_for(seconds=interval),
        id=SCHEDULER_JOB_LIA_MAILBOX_SWEEP,
        name="LIA's own mailbox sweep",
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=interval,
    )
    logger.info("lia_mailbox_sweep_scheduled", interval_seconds=interval)
