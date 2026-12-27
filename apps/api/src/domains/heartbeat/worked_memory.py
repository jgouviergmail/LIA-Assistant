"""What the heartbeat's work found nothing worth telling about, kept for a few hours.

A pass runs every half hour on the same sources. A subject whose work found nothing,
kept nowhere, would be retained and worked again at each pass: paid calls for a silence.
So it is kept here, for ``heartbeat_worked_memory_hours``, and shown to the next decisions
as LOOKED INTO RECENTLY (``heartbeat_decision_work_user_prompt``), newest first.

It fails open, as a cost guard does: a store that cannot be read shows nothing, one that
cannot be written is said in the log, and neither stops a pass.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog

from src.core.config import settings
from src.core.constants import HEARTBEAT_WORKED_MEMORY_MAX, REDIS_KEY_HEARTBEAT_WORKED_PREFIX
from src.domains.heartbeat.context_sources import format_utc_datetime
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

#: A subject is the decision's own reason, one or two sentences: kept whole up to this.
_SUBJECT_MAX_CHARS: Final = 400


def _key(user_id: UUID) -> str:
    return f"{REDIS_KEY_HEARTBEAT_WORKED_PREFIX}{user_id}"


async def remember_worked(user_id: UUID, subject: str, *, now: datetime) -> None:
    """Keep a subject the work found nothing worth telling about.

    Args:
        user_id: The person.
        subject: What the decision retained (its reason).
        now: The instant the work ended.
    """
    entry = json.dumps(
        {"at": now.astimezone(UTC).isoformat(), "subject": subject[:_SUBJECT_MAX_CHARS]}
    )
    try:
        redis = await get_redis_cache()
        async with redis.pipeline(transaction=True) as pipe:
            pipe.lpush(_key(user_id), entry)
            pipe.ltrim(_key(user_id), 0, HEARTBEAT_WORKED_MEMORY_MAX - 1)
            pipe.expire(_key(user_id), settings.heartbeat_worked_memory_hours * 3600)
            await pipe.execute()
    except Exception as exc:  # noqa: BLE001 — a cost guard never stops a pass
        logger.warning(
            "heartbeat_worked_memory_write_failed",
            user_id=str(user_id),
            error_type=type(exc).__name__,
        )


async def recent_worked(user_id: UUID, *, zone: ZoneInfo, now: datetime) -> list[dict[str, str]]:
    """The subjects worked for nothing within the memory, newest first.

    Args:
        user_id: The person.
        zone: Their zone: each instant is shown on their clock, like the recent notifications.
        now: The instant the pass runs at.

    Returns:
        ``{created_at, subject}`` per subject still within ``heartbeat_worked_memory_hours``;
        none when the store cannot be read.
    """
    try:
        raw = await (await get_redis_cache()).lrange(
            _key(user_id), 0, HEARTBEAT_WORKED_MEMORY_MAX - 1
        )
    except Exception as exc:  # noqa: BLE001 — a cost guard never stops a pass
        logger.warning(
            "heartbeat_worked_memory_read_failed",
            user_id=str(user_id),
            error_type=type(exc).__name__,
        )
        return []
    since = now - timedelta(hours=settings.heartbeat_worked_memory_hours)
    kept: list[dict[str, str]] = []
    for item in raw:
        entry = _entry(item)
        if entry is not None and entry[0] >= since:
            kept.append({"created_at": format_utc_datetime(entry[0], zone), "subject": entry[1]})
    return kept


def _entry(item: Any) -> tuple[datetime, str] | None:
    """One stored subject read back, or None when it does not read as one."""
    try:
        value = json.loads(item)
        at = datetime.fromisoformat(value["at"])
        subject = str(value["subject"])
    except ValueError, TypeError, KeyError:
        return None
    return (at, subject) if at.tzinfo is not None else None


__all__ = ["recent_worked", "remember_worked"]
