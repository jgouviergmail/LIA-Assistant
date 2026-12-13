"""One request per ``Idempotency-Key``: a retried request observes the turn its first one started.

A key is claimed with an owner token and a short lease, bound to the request's handle once the
turn is admitted (which extends it to its lifetime), and released on every outcome where no turn
ran — a refusal, a confirmation waiting, a busy account, a question found at admission — so a
retry after « busy » gets a turn of its own, never the observation of a run that never existed.
A worker that dies between the claim and the handle leaves a lease that expires by itself.

Each step is ONE Lua script over a Redis hash (``owner``, ``digest``, ``handle``): the claim
creates it only when absent, and binding or releasing is conditioned on the owner token, so a
stale owner can neither bind nor release a key someone else holds. The counting store failing
admits nothing (503), like the rate windows.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, NoReturn
from uuid import UUID

import structlog
from fastapi import status
from redis.exceptions import RedisError

from src.core.config import settings
from src.core.constants import REDIS_KEY_EXTERNAL_ACCESS_PREFIX
from src.domains.external_access import errors
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

#: A retry is asked to wait this long while the first request is being admitted.
IN_PROGRESS_RETRY_SECONDS: Final = 2
#: How long a device waits when the store cannot be read.
_UNAVAILABLE_RETRY_SECONDS: Final = 60

_CLAIM = """
if redis.call('exists', KEYS[1]) == 0 then
    redis.call('hset', KEYS[1], 'owner', ARGV[1], 'digest', ARGV[2])
    redis.call('expire', KEYS[1], ARGV[3])
    return {'new', '', ''}
end
local held = redis.call('hmget', KEYS[1], 'digest', 'handle')
return {'held', held[1] or '', held[2] or ''}
"""

_BIND = """
if redis.call('hget', KEYS[1], 'owner') == ARGV[1] then
    redis.call('hset', KEYS[1], 'handle', ARGV[2])
    redis.call('expire', KEYS[1], ARGV[3])
    return 1
end
return 0
"""

_RELEASE = """
if redis.call('hget', KEYS[1], 'owner') == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


class ClaimKind(StrEnum):
    """What a request found under its key."""

    NEW = "new"
    REPLAY = "replay"
    IN_PROGRESS = "in_progress"
    MISMATCH = "mismatch"


@dataclass(frozen=True, slots=True)
class Claim:
    """A request's standing under its key."""

    kind: ClaimKind
    owner: str | None = None
    handle: str | None = None


def payload_digest(**payload: object) -> str:
    """The fingerprint of what a request asks, retries included, its wait apart.

    Args:
        **payload: The request's fields that make it the same request.

    Returns:
        A SHA-256 hex digest of their canonical JSON.
    """
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _key(user_id: UUID, grant_id: UUID, idempotency_key: str) -> str:
    digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
    return f"{REDIS_KEY_EXTERNAL_ACCESS_PREFIX}:idem:{user_id}:{grant_id}:{digest}"


def _unavailable(error: RedisError, user_id: UUID) -> NoReturn:
    logger.warning(
        "external_access_idempotency_unavailable",
        user_id=str(user_id),
        error_type=type(error).__name__,
    )
    errors.raise_external_access_refused(
        errors.ADMISSION_UNAVAILABLE,
        status.HTTP_503_SERVICE_UNAVAILABLE,
        headers={"Retry-After": str(_UNAVAILABLE_RETRY_SECONDS)},
    )


async def claim(user_id: UUID, grant_id: UUID, idempotency_key: str, digest: str) -> Claim:
    """Claim a key for a request, or say what already holds it.

    Args:
        user_id: The account.
        grant_id: The key of the device (an ``Idempotency-Key`` is a device's own).
        idempotency_key: What the device sent.
        digest: The request's :func:`payload_digest`.

    Returns:
        ``NEW`` with the owner token; ``REPLAY`` with the bound handle; ``IN_PROGRESS``
        while the first request is being admitted; ``MISMATCH`` for another payload.

    Raises:
        BaseAPIException: 503 when the store cannot be read.
    """
    owner = uuid.uuid4().hex
    try:
        redis = await get_redis_cache()
        state, held_digest, handle = await redis.eval(
            _CLAIM,
            1,
            _key(user_id, grant_id, idempotency_key),
            owner,
            digest,
            settings.external_access_idempotency_lease_seconds,
        )
    except RedisError as error:
        _unavailable(error, user_id)
    if _text(state) == "new":
        return Claim(ClaimKind.NEW, owner=owner)
    if _text(held_digest) != digest:
        return Claim(ClaimKind.MISMATCH)
    bound = _text(handle)
    return Claim(ClaimKind.REPLAY, handle=bound) if bound else Claim(ClaimKind.IN_PROGRESS)


async def bind(
    user_id: UUID, grant_id: UUID, idempotency_key: str, owner: str, handle: str
) -> bool:
    """Bind a claimed key to the admitted request's handle, for the key's whole lifetime.

    Args:
        user_id: The account.
        grant_id: The device's key.
        idempotency_key: What the device sent.
        owner: The token the claim returned.
        handle: The admitted request's sealed handle.

    Returns:
        False when the claim is no longer this owner's (its lease ran out).
    """
    try:
        redis = await get_redis_cache()
        bound = await redis.eval(
            _BIND,
            1,
            _key(user_id, grant_id, idempotency_key),
            owner,
            handle,
            settings.external_access_idempotency_ttl_seconds,
        )
    except RedisError as error:
        # The turn runs anyway; a retry with this key would start another one, which the
        # person's own Stop or the busy account bounds.
        logger.warning(
            "external_access_idempotency_bind_failed",
            user_id=str(user_id),
            error_type=type(error).__name__,
        )
        return False
    return bool(bound)


async def release(user_id: UUID, grant_id: UUID, idempotency_key: str, owner: str) -> None:
    """Free a key no turn ran under; another owner's key is never touched.

    Args:
        user_id: The account.
        grant_id: The device's key.
        idempotency_key: What the device sent.
        owner: The token the claim returned.
    """
    try:
        redis = await get_redis_cache()
        await redis.eval(_RELEASE, 1, _key(user_id, grant_id, idempotency_key), owner)
    except RedisError as error:
        # The lease expires by itself: a retry waits at most that long.
        logger.warning(
            "external_access_idempotency_release_failed",
            user_id=str(user_id),
            error_type=type(error).__name__,
        )


def _text(value: object) -> str:
    return value.decode("utf-8") if isinstance(value, bytes) else str(value or "")
