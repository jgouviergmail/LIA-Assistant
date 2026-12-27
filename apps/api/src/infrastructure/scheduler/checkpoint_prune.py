"""Leader sweep that prunes the checkpoint history of idle conversations.

Every step of every turn saves a checkpoint and a turn reads only the latest: the
sweep hands the runtimes nothing runs on to the one door that prunes them
(``conversations/checkpoint_pruning``, ADR-022 amendment 2026-12-23), a batch at a
time. It holds no transaction of its own: each prune opens and commits its own.
"""

import time
from collections import Counter

import structlog

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_CHECKPOINT_PRUNE
from src.domains.conversations.checkpoint_pruning import (
    PruneOutcome,
    prunable_runtimes,
    prune_idle_runtime,
)
from src.domains.conversations.checkpointer import get_checkpointer
from src.infrastructure.database.errors import database_error_fields
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)
from src.infrastructure.observability.metrics_agents import checkpoint_operations_total

logger = structlog.get_logger(__name__)


async def prune_checkpoint_history() -> dict[str, int]:
    """Prune what one batch allows and say what became of every runtime offered.

    Returns:
        How many runtimes ended in each ``PruneOutcome``, and how many ``failed``.

    Raises:
        Exception: The sweep could not read what to prune.
    """
    started = time.perf_counter()
    try:
        saver = await get_checkpointer()
        outcomes: Counter[PruneOutcome] = Counter()
        failed = 0
        for runtime_id in await prunable_runtimes(
            saver, limit=settings.checkpoint_prune_batch_size
        ):
            try:
                outcome = await prune_idle_runtime(saver, runtime_id)
            except Exception as exc:
                # One runtime's failure never costs the others their prune.
                failed += 1
                background_job_errors_total.labels(job_name=SCHEDULER_JOB_CHECKPOINT_PRUNE).inc()
                checkpoint_operations_total.labels(operation="prune", status="error").inc()
                logger.warning(
                    "checkpoint_prune_failed",
                    runtime_id=str(runtime_id),
                    error_type=type(exc).__name__,
                    **database_error_fields(exc),
                )
                continue
            outcomes[outcome] += 1
            status = "success" if outcome is PruneOutcome.PRUNED else "skipped"
            checkpoint_operations_total.labels(operation="prune", status=status).inc()
        result = {outcome.value: outcomes[outcome] for outcome in PruneOutcome}
        result["failed"] = failed
        logger.info("checkpoint_prune_sweep", **result)
        return result
    except Exception as exc:
        background_job_errors_total.labels(job_name=SCHEDULER_JOB_CHECKPOINT_PRUNE).inc()
        logger.warning("checkpoint_prune_sweep_failed", error_type=type(exc).__name__)
        raise
    finally:
        background_job_duration_seconds.labels(job_name=SCHEDULER_JOB_CHECKPOINT_PRUNE).observe(
            time.perf_counter() - started
        )
