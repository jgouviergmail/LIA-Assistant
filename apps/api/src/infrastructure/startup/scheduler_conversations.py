"""Retired runtimes remain cleanup work while discussion creation is disabled.

The working state of live discussions is maintained here too: their checkpoint
history is pruned to what the next turn reads (ADR-022 amendment 2026-12-23).
"""

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core.config import settings
from src.core.constants import (
    SCHEDULER_JOB_CHECKPOINT_PRUNE,
    SCHEDULER_JOB_CONVERSATION_CLEANUP,
)
from src.infrastructure.scheduler.checkpoint_prune import prune_checkpoint_history
from src.infrastructure.scheduler.conversation_cleanup import cleanup_conversations
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for


def register_conversation_cleanup(scheduler: AsyncIOScheduler) -> None:
    """Register bounded leader work before the election starts the scheduler."""
    scheduler.add_job(
        cleanup_conversations,
        trigger="interval",
        seconds=settings.conversation_cleanup_interval_seconds,
        jitter=jitter_seconds_for(seconds=settings.conversation_cleanup_interval_seconds),
        id=SCHEDULER_JOB_CONVERSATION_CLEANUP,
        name="Cleanup retired conversation runtimes",
        replace_existing=True,
        max_instances=1,
    )


def register_checkpoint_prune(scheduler: AsyncIOScheduler) -> None:
    """Register the leader's prune of checkpoint histories, unless switched off.

    One sweep at a time: a history the previous sweep is still pruning is never pruned
    by a second one.
    """
    if not settings.checkpoint_prune_enabled:
        return
    scheduler.add_job(
        prune_checkpoint_history,
        trigger="interval",
        seconds=settings.checkpoint_prune_interval_seconds,
        jitter=jitter_seconds_for(seconds=settings.checkpoint_prune_interval_seconds),
        id=SCHEDULER_JOB_CHECKPOINT_PRUNE,
        name="Prune checkpoint history of idle conversations",
        replace_existing=True,
        max_instances=1,
    )
