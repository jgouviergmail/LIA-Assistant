"""The city name of a point, for the surfaces that show the weather's place.

Neutral connectors home: read by the briefing's weather card, the heartbeat and
the interests' local anchor (keeping it in heartbeat created the
heartbeat<->interests runtime cycle — F009 guard).

Google Geocoding answers (``google_reverse_city``, billed to the account through
the caller's tracker); a Redis cache keyed on a coarse coordinate bucket
(3 decimals ≈ 100 m) shares the answer between users — the key is derived from
public coordinates only.

Failures are swallowed and return ``None``: a card or a notification omits the
city rather than fail. A screen that must not pay for the name (the agenda's
weather) reads the bucket alone through :func:`cached_city_name`.
"""

from __future__ import annotations

import structlog

from src.core.constants import LAST_KNOWN_LOCATION_GEOCODE_CACHE_TTL_SECONDS
from src.domains.connectors.clients.google_geocoding_helpers import google_reverse_city
from src.infrastructure.observability.metrics_heartbeat import (
    user_location_geocode_total,
)

logger = structlog.get_logger(__name__)

_REDIS_KEY_PREFIX = "heartbeat:geocode:"


def _cache_key(lat: float, lon: float) -> str:
    """Build a Redis key bucketed at 3 decimals (≈100m granularity)."""
    return f"{_REDIS_KEY_PREFIX}{lat:.3f}:{lon:.3f}"


def _as_text(cached: str | bytes) -> str:
    """A cached name as text, whichever way the Redis client returned it."""
    return cached if isinstance(cached, str) else cached.decode()


async def cached_city_name(lat: float, lon: float) -> str | None:
    """The name a previous reader already resolved for this point's bucket.

    For a screen that must not pay for a geocoding call (the agenda's weather,
    2026-11-26): it reads the bucket every reader shares and nothing else — a
    miss is no name, never a request to Google. Never raises.

    Args:
        lat: Latitude in degrees.
        lon: Longitude in degrees.

    Returns:
        The cached city name, or ``None`` when no reader resolved it yet.
    """
    try:
        from src.infrastructure.cache.redis import get_redis_cache

        redis = await get_redis_cache()
        if redis is None:
            return None
        cached = await redis.get(_cache_key(lat, lon))
        return _as_text(cached) if cached else None
    except Exception as exc:
        logger.debug("geocode_cache_read_failed", error_type=type(exc).__name__)
        return None


async def resolve_city_name(lat: float, lon: float) -> str | None:
    """Return a human-readable city name for the given coordinates.

    Uses a Redis cache (TTL = ``LAST_KNOWN_LOCATION_GEOCODE_CACHE_TTL_SECONDS``)
    so a bucket is geocoded once for every reader; on a miss, asks Google
    Geocoding and stores the answer. Never raises.

    Args:
        lat: Latitude in degrees.
        lon: Longitude in degrees.

    Returns:
        The resolved city name, or ``None`` if unavailable.
    """
    cache_key = _cache_key(lat, lon)

    redis = None
    try:
        from src.infrastructure.cache.redis import get_redis_cache

        redis = await get_redis_cache()
        if redis is not None:
            cached = await redis.get(cache_key)
            if cached:
                user_location_geocode_total.labels(result="cache_hit").inc()
                return _as_text(cached)
    except Exception as exc:
        logger.debug("geocode_cache_read_failed", error=str(exc))

    if redis is None:
        user_location_geocode_total.labels(result="redis_down").inc()

    resolved = await google_reverse_city(lat, lon)
    if resolved is None:
        user_location_geocode_total.labels(result="api_error").inc()
        return None
    city = resolved[0]

    user_location_geocode_total.labels(result="api_hit").inc()

    if redis is not None:
        try:
            await redis.set(
                cache_key,
                city,
                ex=LAST_KNOWN_LOCATION_GEOCODE_CACHE_TTL_SECONDS,
            )
        except Exception as exc:
            logger.debug("geocode_cache_write_failed", error=str(exc))

    return city
