"""What an update of the feed keeps until the next one (ADR-422).

The provider answers an update read (the agenda, the tasks, the weather…) are kept in Redis for
the person's interval, plus a grace, so every display until the next update draws the same
cards without asking a provider again. A reading of a moment, rebuilt by the next update: the
feed says its instant (``built_at``) and the person can force the next one.

Two failures stay apart: nothing kept (the update runs) and Redis unreachable
(``KeptStoreUnavailable``: the display draws LIA's own records and says the remote sources
unavailable — never a provider read per display). The refresh button's floor expires OPEN when
Redis fails: our own throttle is never why a request fails (ADR-254).
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

import structlog
from pydantic import AwareDatetime, BaseModel, Field, JsonValue, ValidationError
from redis.exceptions import RedisError

from src.core.constants import FEED_CACHE_PREFIX
from src.domains.feed.constants import FeedKind
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

_KEPT: Final = "kept"
_FORCED: Final = "forced"


class KeptStoreUnavailable(Exception):
    """Redis could not be read: nothing can be said of what the last update kept."""


class KeptFeed(BaseModel):
    """The last update: its instant and the provider answers it read."""

    built_at: AwareDatetime = Field(description="When the update ran.")
    answers: dict[FeedKind, JsonValue] = Field(
        default_factory=dict,
        description="Each remote source's answer the update read; a source that failed is absent.",
    )


def _key(user_id: UUID, name: str) -> str:
    return f"{FEED_CACHE_PREFIX}:{user_id}:{name}"


async def read_kept(user_id: UUID) -> KeptFeed | None:
    """What the account's last update kept.

    Args:
        user_id: The account.

    Returns:
        The kept update, or None when there is none (never run, expired, unreadable payload).

    Raises:
        KeptStoreUnavailable: Redis could not be read.
    """
    try:
        redis = await get_redis_cache()
        raw = await redis.get(_key(user_id, _KEPT))
    except (RedisError, OSError) as exc:
        raise KeptStoreUnavailable from exc
    if raw is None:
        return None
    try:
        return KeptFeed.model_validate_json(raw)
    except ValidationError:
        # A payload an older release wrote: the next update replaces it.
        logger.info("feed_kept_unreadable", user_id=str(user_id))
        return None


async def write_kept(user_id: UUID, kept: KeptFeed, ttl_seconds: int) -> bool:
    """Keep an update until the next one.

    Args:
        user_id: The account.
        kept: The update.
        ttl_seconds: How long it is kept.

    Returns:
        Whether Redis kept it (a failure is logged, never raised: the update stands).
    """
    try:
        redis = await get_redis_cache()
        await redis.set(_key(user_id, _KEPT), kept.model_dump_json(), ex=max(1, ttl_seconds))
    except (RedisError, OSError) as exc:
        logger.warning("feed_kept_not_written", user_id=str(user_id), error_type=type(exc).__name__)
        return False
    return True


async def forced_too_soon(user_id: UUID, min_interval_seconds: int) -> bool:
    """Whether the person forced an update less than ``min_interval_seconds`` ago.

    Marks this press otherwise, so two presses in a row ask the providers once.

    Args:
        user_id: The account.
        min_interval_seconds: The floor between two forced updates (0: no floor).

    Returns:
        True when this press comes too soon; False when it may run (Redis failing included).
    """
    if min_interval_seconds <= 0:
        return False
    try:
        redis = await get_redis_cache()
        marked = await redis.set(_key(user_id, _FORCED), "1", ex=min_interval_seconds, nx=True)
    except (RedisError, OSError) as exc:
        logger.warning(
            "feed_refresh_floor_unread", user_id=str(user_id), error_type=type(exc).__name__
        )
        return False
    return not marked
