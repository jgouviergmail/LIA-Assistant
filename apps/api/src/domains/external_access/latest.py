"""The latest request a key started, for a device that cannot read response headers.

An iPhone Shortcut reads the body of an answer and nothing else: neither ``X-LIA-Status`` nor the
handle in ``X-LIA-Request``. When a turn outlasts the device's wait, the Shortcut is told that LIA
is still working on it, and the person asks again with a second Shortcut that names no handle:
``GET /assistant/requests/latest``. The handle of each admitted request is kept for its key, for
the handle's lifetime; it opens only for that key, like any handle.
"""

from __future__ import annotations

from uuid import UUID

import structlog
from fastapi import status
from redis.exceptions import RedisError

from src.core.config import settings
from src.core.constants import REDIS_KEY_EXTERNAL_ACCESS_PREFIX
from src.domains.external_access import errors
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

#: How long a device waits when the store cannot be read.
_UNAVAILABLE_RETRY_SECONDS = 60


def _key(user_id: UUID, grant_id: UUID) -> str:
    return f"{REDIS_KEY_EXTERNAL_ACCESS_PREFIX}:latest:{user_id}:{grant_id}"


async def remember_latest(user_id: UUID, grant_id: UUID, handle: str) -> None:
    """Keep an admitted request's handle as its key's latest; never fails the turn.

    Args:
        user_id: The account.
        grant_id: The key.
        handle: The admitted request's sealed handle.
    """
    try:
        redis = await get_redis_cache()
        await redis.set(
            _key(user_id, grant_id), handle, ex=settings.external_access_handle_ttl_seconds
        )
    except RedisError as error:
        # The device still has the handle in its headers; only a header-blind one loses « latest ».
        logger.warning(
            "external_access_latest_not_kept",
            user_id=str(user_id),
            error_type=type(error).__name__,
        )


async def latest_handle(user_id: UUID, grant_id: UUID) -> str:
    """The handle of the latest request this key started.

    Args:
        user_id: The account.
        grant_id: The key.

    Returns:
        The sealed handle.

    Raises:
        BaseAPIException: 404 ``external_access_request_unknown`` when the key started none
            within the handles' lifetime; 503 when the store cannot be read.
    """
    try:
        redis = await get_redis_cache()
        value = await redis.get(_key(user_id, grant_id))
    except RedisError as error:
        logger.warning(
            "external_access_latest_unreadable",
            user_id=str(user_id),
            error_type=type(error).__name__,
        )
        errors.raise_external_access_refused(
            errors.ADMISSION_UNAVAILABLE,
            status.HTTP_503_SERVICE_UNAVAILABLE,
            headers={"Retry-After": str(_UNAVAILABLE_RETRY_SECONDS)},
        )
    if not value:
        errors.raise_external_access_refused(errors.REQUEST_UNKNOWN, status.HTTP_404_NOT_FOUND)
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)
