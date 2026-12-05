"""The worker boot's liveness lock: started by the lifespan, released by its shutdown (ADR-123).

Each worker boot holds a PostgreSQL session lock for its whole life, so that its end is
attested by the server (ADR-378 amendment 2026-12-04). The boot never waits for it: until
the lock is held, what the worker admits is simply not attested.
"""

import structlog

from src.core.config import settings
from src.core.worker_identity import WORKER_BOOT_ID
from src.infrastructure.database.worker_liveness import WorkerLiveness

logger = structlog.get_logger(__name__)


def start_worker_liveness() -> WorkerLiveness:
    """Begin holding this boot's liveness lock, in the background.

    Returns:
        The holder, which the shutdown stops as its last database act.
    """
    holder = WorkerLiveness(WORKER_BOOT_ID, str(settings.database_url))
    holder.start()
    return holder


async def stop_worker_liveness(holder: WorkerLiveness | None) -> None:
    """Release the lock with its session: from then on, PostgreSQL attests this boot is gone.

    Args:
        holder: The holder ``start_worker_liveness`` returned, or None when it never started.
    """
    if holder is None:
        return
    try:
        await holder.stop()
    except Exception as exc:
        # The process exits right after: its session, hence its lock, ends with it.
        logger.warning("worker_liveness_stop_failed", error_type=type(exc).__name__)
