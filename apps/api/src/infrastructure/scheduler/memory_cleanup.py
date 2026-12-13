"""Nightly memory cleanup: what each memory lets go of by its age (ADR-415, ADR-416).

Three steps, each one statement over every account:

1. the supersession trail is purged of the rows that left the active set more than
   ``MEMORY_INVALIDATED_RETENTION_DAYS`` ago (ADR-235) — a fact that faded that long
   ago is then gone for good;
2. every passing fact (unpinned, no directive) nothing recalled for ITS owner's count
   of days fades: it leaves the active set, marked ``forgotten``, and stays restorable
   while the trail keeps it (``memories/forgetting.py``);
3. the exchange history is emptied of what was said longer ago than ITS owner's count
   of days (``conversations/exchange_history.py``): the weak memory has no trail, an
   exchange erased is gone.

Nothing lasting fades: a pinned memory and a directive are never read by step 2, and
no score of use or importance decides anything.

Runs daily at the configured hour (default: 4 AM UTC), before the consolidation.
"""

import time
from collections import Counter
from typing import Any

import structlog

from src.core.config import settings
from src.core.constants import SCHEDULER_JOB_MEMORY_CLEANUP
from src.domains.conversations.exchange_history import purge_aged_exchanges
from src.domains.memories.forgetting import forget_passing_facts
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.locks import SchedulerLock
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)

logger = structlog.get_logger(__name__)


async def _purge_invalidated_trail() -> int:
    """Purge invalidated rows past retention (Lot 2-B1, ADR-235). Own session."""
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        from src.domains.memories.repository import MemoryRepository

        return await MemoryRepository(db).delete_invalidated_older_than(
            days=settings.memory_invalidated_retention_days
        )


async def cleanup_memories() -> dict[str, Any]:
    """Purge the trail past its window, then fade the passing facts nothing recalled.

    Metrics:
        - background_job_duration_seconds{job_name="memory_cleanup"}
        - background_job_errors_total{job_name="memory_cleanup"}

    Returns:
        Exact counts: ``forgotten`` (facts that faded), ``by_category``, ``accounts``
        (accounts that lost at least one), ``trail_purged`` (rows deleted for good),
        ``exchanges_erased`` (exchanges past their owner's count of days) and
        ``exchange_accounts`` (accounts whose history lost at least one); or a
        ``skipped`` status when another worker holds the job's lock.
    """
    from src.infrastructure.database.session import get_db_context

    # Acquire distributed lock to prevent duplicate execution across workers
    redis = await get_redis_cache()
    if redis:
        async with SchedulerLock(redis, SCHEDULER_JOB_MEMORY_CLEANUP) as lock:
            if not lock.acquired:
                return {"status": "skipped", "reason": "lock_busy"}

    start_time = time.perf_counter()
    job_name = "memory_cleanup"

    try:
        # The trail first: what faded long ago leaves before today's facts join it.
        trail_purged = await _purge_invalidated_trail()
        async with get_db_context() as db:
            forgotten = await forget_passing_facts(db)
        # Its own session, like each step: one statement, committed alone.
        async with get_db_context() as db:
            erased = await purge_aged_exchanges(db)

        stats: dict[str, Any] = {
            "forgotten": len(forgotten),
            "by_category": dict(Counter(category for _owner, category in forgotten)),
            "accounts": len({owner for owner, _category in forgotten}),
            "trail_purged": trail_purged,
            "exchanges_erased": sum(erased.values()),
            "exchange_accounts": len(erased),
        }
        duration = time.perf_counter() - start_time
        background_job_duration_seconds.labels(job_name=job_name).observe(duration)
        logger.info("memory_cleanup_completed", duration_seconds=round(duration, 3), **stats)
        return stats

    except Exception as e:
        background_job_errors_total.labels(job_name=job_name).inc()
        duration = time.perf_counter() - start_time
        background_job_duration_seconds.labels(job_name=job_name).observe(duration)

        logger.exception(
            "memory_cleanup_failed",
            error_type=type(e).__name__,
            duration_seconds=round(duration, 3),
        )
        raise
