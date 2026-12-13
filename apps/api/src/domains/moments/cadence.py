"""When an account's calendar is read again for its anticipated moments (owner decision 2026-12-12).

Detection and service run on two clocks. The sweep serves what is due at every pass, and
re-reads the one event a moment is about just before serving it; it reads an account's calendar
to DETECT only when something new may be there: at most every
``moments_detect_interval_minutes``, and right after an event it read ends, since a follow-up is
filed once its event has ended. An invitation or an absence is filed hours ahead, so the slower
clock costs it nothing; an event created or moved after the last read is seen at the next one,
at most the interval later. With the default 9-22 h window, a read at every five-minute pass was
156 calendar reads and 156 register rows a day per account; this is 26, plus one per event.

The clock is a Redis mark per account (family ``moments:detected``, USER_RUNTIME): present, the
pass serves without reading; absent, it reads. Only a pass whose read did not fail marks the
account — a failed read is tried again at the next pass, as before —, and a Redis that cannot
answer is a pass that reads: never fewer reads than the moments need, never more than before.
"""

from __future__ import annotations

import math
from datetime import datetime
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import REDIS_KEY_MOMENTS_DETECTED_PREFIX
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)


def _key(user_id: UUID) -> str:
    return f"{REDIS_KEY_MOMENTS_DETECTED_PREFIX}{user_id}"


def hold_seconds(now: datetime, next_end: datetime | None) -> int:
    """How long an account just read is left unread: the interval, or until an event ends.

    Args:
        now: The instant the pass ran at.
        next_end: When an event the pass read ends next, if one does.

    Returns:
        The mark's lifetime in seconds, at least one.
    """
    interval = settings.moments_detect_interval_minutes * 60
    if next_end is None:
        return interval
    return max(1, min(interval, math.ceil((next_end - now).total_seconds())))


async def detection_due(user_id: UUID) -> bool:
    """Whether this pass reads the account's calendar to detect moments.

    Args:
        user_id: The account.

    Returns:
        False while a recent read's mark holds; True otherwise, and when Redis cannot say.
    """
    try:
        redis = await get_redis_cache()
        return not await redis.exists(_key(user_id))
    except Exception as exc:  # noqa: BLE001 - a clock that cannot answer reads, as before
        logger.warning("moments_detect_clock_unread", error_type=type(exc).__name__)
        return True


async def detection_done(user_id: UUID, *, now: datetime, next_end: datetime | None) -> None:
    """Mark an account read: its next read waits for the interval, or for an event's end.

    Never raises: an account left unmarked is read again at the next pass.

    Args:
        user_id: The account.
        now: The instant the pass ran at.
        next_end: When an event the pass read ends next, if one does.
    """
    try:
        redis = await get_redis_cache()
        await redis.set(_key(user_id), "1", ex=hold_seconds(now, next_end))
    except Exception as exc:  # noqa: BLE001 - unmarked, the next pass reads again
        logger.warning("moments_detect_clock_unwritten", error_type=type(exc).__name__)


__all__ = ["detection_done", "detection_due", "hold_seconds"]
