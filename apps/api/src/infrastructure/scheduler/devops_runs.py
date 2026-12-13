"""The pass that closes and tells the operations runs nobody follows any more (ADR-408).

A run of the Claude CLI goes on, on its host, whatever happens to the worker
that was following it — including a restart of LIA by the very action the run
performs. This pass, run by the scheduler's leader, is what brings its answer
back: it closes each such run from the host's own verdict
(``domains.devops.recovery``), then tells its outcome where it was asked
(``domains.agents.devops.delivery``).

It then counts, from the rows, what still waits — the open runs, the age of the
oldest, the outcomes nobody was told — and stamps its own end: an alert reads
those figures, and the stamp's age when the figures stop being refreshed.

It lives here because it joins two domains that must not import each other:
``devops`` knows runs and hosts, ``agents`` knows how the chat reads an answer.
A pass with nothing to do is four indexed reads and no call to any host.
"""

from __future__ import annotations

import time

import structlog

from src.core.constants import SCHEDULER_JOB_DEVOPS_RUN_RECOVERY
from src.domains.agents.devops.delivery import tell_settled_runs
from src.domains.devops.journal import Waiting, count_waiting
from src.domains.devops.recovery import settle_abandoned_runs
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)
from src.infrastructure.observability.metrics_devops import (
    devops_oldest_open_run_seconds,
    devops_recovery_last_pass_timestamp_seconds,
    devops_runs_open,
    devops_runs_untold,
)

logger = structlog.get_logger(__name__)


async def _what_waits() -> Waiting:
    """What waits in the journal, on a short transaction of its own."""
    async with get_db_context() as db:
        return await count_waiting(db)


async def recover_devops_runs() -> None:
    """Close the runs nobody follows, tell them, then count what still waits.

    Never raises: a pass that fails is counted and logged by its type, and the
    next one starts from the rows, which hold everything it needs. Only a pass
    that ran to its end stamps it.
    """
    started = time.perf_counter()
    try:
        closed = await settle_abandoned_runs()
        told = await tell_settled_runs()
        waiting = await _what_waits()
        devops_runs_open.set(waiting.open)
        devops_oldest_open_run_seconds.set(waiting.oldest_open_seconds)
        devops_runs_untold.set(waiting.untold)
        devops_recovery_last_pass_timestamp_seconds.set_to_current_time()
    except Exception as exc:
        background_job_errors_total.labels(job_name=SCHEDULER_JOB_DEVOPS_RUN_RECOVERY).inc()
        logger.error("devops_run_recovery_failed", error_type=type(exc).__name__)
        return
    finally:
        background_job_duration_seconds.labels(job_name=SCHEDULER_JOB_DEVOPS_RUN_RECOVERY).observe(
            time.perf_counter() - started
        )
    if closed or told:
        logger.info("devops_run_recovery_pass", closed=closed, told=told)
