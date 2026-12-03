"""Atomic publication of source observations, with retention separate from freshness."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.exceptions import RedisError

from src.domains.media.stream_models import Observation
from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)

_PUBLISH = """
local previous = redis.call('GET', KEYS[1])
if previous then
    local ok, old = pcall(cjson.decode, previous)
    if ok and type(old) == 'table' and type(old.stamp) == 'string' then
        if old.stamp >= ARGV[1] then return 0 end
    end
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', ARGV[3])
return 1
"""
_DISCARD_INVALID = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


class _Envelope(BaseModel):
    """Fixed-width UTC stamp gives Lua exact ordering without floating point loss."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    stamp: str = Field(
        min_length=27, max_length=27, description="UTC instant, fixed microsecond precision."
    )
    value: str = Field(
        description="Validated observation JSON, with its original exclusive deadline."
    )


def _stamp(value: Observation) -> str:
    """Use a fixed-width ISO instant, including years before the four-digit present."""
    return (
        value.observed_at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    )


async def _discard_invalid(key: str, raw: str | bytes) -> None:
    """Remove only the corrupt value read, never a concurrent valid replacement."""
    try:
        await (await get_redis_cache()).eval(_DISCARD_INVALID, 1, key, raw)
    except RedisError as error:
        logger.warning("media_tmdb_cache_unwritable", error_type=type(error).__name__)


async def read_observation[M: Observation](
    key: str,
    model: type[M],
    *,
    now: datetime,
    allow_stale: bool = False,
    matches: Callable[[M], bool] | None = None,
) -> M | None:
    """Read a validated source observation; cache retention grants no freshness.

    Args:
        key: Complete public source identity, including region where relevant.
        model: Expected projection schema.
        now: Aware current instant, supplied explicitly for deterministic readers.
        allow_stale: Let a dated-result reader retain expired facts.
        matches: Check that the source identity agrees with its cache key.

    Returns:
        The original observation, or none on absence, corruption or a future stamp.
    """
    try:
        raw = await (await get_redis_cache()).get(key)
    except RedisError as error:
        logger.warning("media_tmdb_cache_unreadable", error_type=type(error).__name__)
        return None
    if raw is None:
        return None
    try:
        envelope = _Envelope.model_validate_json(raw)
        value = model.model_validate_json(envelope.value)
    except ValidationError:
        logger.debug("media_tmdb_observation_invalid", model=model.__name__)
        await _discard_invalid(key, raw)
        return None
    if (
        envelope.stamp != _stamp(value)
        or value.observed_at > now
        or (matches is not None and not matches(value))
    ):
        await _discard_invalid(key, raw)
        return None
    return value if allow_stale or value.is_fresh(now) else None


async def write_observation(key: str, value: Observation, *, retention_seconds: int) -> bool:
    """Publish only a newer successful observation; equal writes never renew retention.

    Args:
        key: Complete source identity.
        value: Validated source observation, not a reconstruction timestamp.
        retention_seconds: How long to retain dated data, independent of freshness.

    Returns:
        Whether Redis admitted this publication. Failure leaves the previous value alone.

    Raises:
        ValueError: Retention must expire, including for successful empty results.
    """
    if retention_seconds <= 0:
        raise ValueError("An observation must have bounded retention")
    envelope = _Envelope(stamp=_stamp(value), value=value.model_dump_json())
    try:
        result = await (await get_redis_cache()).eval(
            _PUBLISH, 1, key, envelope.stamp, envelope.model_dump_json(), retention_seconds
        )
    except RedisError as error:
        logger.warning("media_tmdb_cache_unwritable", error_type=type(error).__name__)
        return False
    return isinstance(result, int) and result == 1
