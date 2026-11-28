"""Instance-wide Redis cache of Google Weather's public answers per point.

The provider's daily summaries and official alerts for a point are the same
for every account standing there: they are cached under a key naming the
point (3 decimals, about 100 m) and the language of their words, never an
account (families declared GLOBAL in ``infrastructure/cache/key_families.py``).
The cache is best-effort both ways: a Redis failure means the provider
answers, never a failed weather read. A cached value is validated against its
declared shape when read back; one that no longer fits is a miss.

No log line carries a key: it names a place.
"""

from __future__ import annotations

import json

import structlog
from pydantic import TypeAdapter, ValidationError

from src.infrastructure.cache.redis import get_redis_cache

logger = structlog.get_logger(__name__)


def point_key(prefix: str, lat: float, lon: float, language: str) -> str:
    """The cache key of a point's answer in one language."""
    return f"{prefix}:{lat:.3f}:{lon:.3f}:{language}"


async def read_point[T](key: str, shape: TypeAdapter[T]) -> T | None:
    """The cached answer under ``key``, or None on a miss, a failure or a stale shape."""
    try:
        redis = await get_redis_cache()
        cached = await redis.get(key)
    except Exception as exc:
        # Best-effort by contract: the provider answers instead.
        logger.debug("weather_cache_read_failed", error_type=type(exc).__name__)
        return None
    if not cached:
        return None
    try:
        return shape.validate_json(cached)
    except ValidationError:
        logger.info("weather_cache_unreadable", family=key.rsplit(":", 3)[0])
        return None


async def write_point(key: str, value: object, ttl_seconds: int) -> None:
    """Cache ``value`` under ``key`` for ``ttl_seconds`` (never without a TTL)."""
    try:
        redis = await get_redis_cache()
        await redis.set(key, json.dumps(value, ensure_ascii=False), ex=ttl_seconds)
    except Exception as exc:
        # Best-effort by contract: the answer is served uncached.
        logger.debug("weather_cache_write_failed", error_type=type(exc).__name__)
