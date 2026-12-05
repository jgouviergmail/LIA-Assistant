"""Dedicated, short-lived Redis pools; diagnostic faults never occupy a business pool."""

from redis.asyncio import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from src.core.config import settings
from src.core.constants import (
    DEBUG_OBSERVATION_COMMAND_CONNECTIONS,
    DEBUG_OBSERVATION_IO_SECONDS,
    DEBUG_OBSERVATION_STREAM_TIMEOUT_SECONDS,
)
from src.infrastructure.debug_observation.presence import PresenceStore


def new_store(*, streaming: bool = False) -> PresenceStore:
    """Construct without connecting; the caller owns aclose on the same loop."""
    base = str(settings.redis_url).rsplit("/", 1)[0]
    client = Redis.from_url(
        f"{base}/{settings.redis_cache_db}",
        encoding="utf-8",
        decode_responses=True,
        max_connections=1 if streaming else DEBUG_OBSERVATION_COMMAND_CONNECTIONS + 1,
        socket_connect_timeout=DEBUG_OBSERVATION_IO_SECONDS,
        socket_timeout=(
            DEBUG_OBSERVATION_STREAM_TIMEOUT_SECONDS if streaming else DEBUG_OBSERVATION_IO_SECONDS
        ),
        retry=Retry(NoBackoff(), 0),
        health_check_interval=0,
        client_name="lia-debug-observation",
    )
    return PresenceStore(
        client,
        lease_ms=settings.debug_observation_lease_ms,
        wake_ms=settings.debug_observation_renew_ms,
        maximum=settings.debug_observation_max_viewers,
        per_owner=settings.debug_observation_max_per_account,
    )
