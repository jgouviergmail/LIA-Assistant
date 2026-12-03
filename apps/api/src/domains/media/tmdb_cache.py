"""Shared validated TMDB object cache; failures are verdicts for waiters, never answers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.exceptions import RedisError

from src.core.constants import MEDIA_TMDB_FAILURE_TTL_SECONDS, MEDIA_TMDB_SHARED_WAIT_SECONDS
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.utils.shared_flight import CLAIM_PREFIX, run_shared_flight

logger = structlog.get_logger(__name__)


class _CachedFailure(BaseModel):
    """What a build met, for the waiters of that build alone (never an answer)."""

    model_config = ConfigDict(frozen=True)

    reason: str = Field(description="The TmdbError's bounded reason.")
    status: int | None = Field(default=None, description="TMDB's HTTP status, if any.")


async def read_cached[M: BaseModel](key: str, model: type[M]) -> M | None:
    """Read a schema-validated entry, treating unavailable or outdated caches as misses."""
    try:
        raw = await (await get_redis_cache()).get(key)
    except RedisError as error:
        logger.warning("media_tmdb_cache_unreadable", error_type=type(error).__name__)
        return None
    if raw is None:
        return None
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        # An entry written by another version of the model: rebuilt, then overwritten.
        logger.debug("media_tmdb_cache_entry_stale", model=model.__name__)
        return None


async def write_cached(key: str, value: BaseModel, ttl_seconds: int) -> None:
    """Publish a bounded public metadata entry without failing its successful reader."""
    try:
        await (await get_redis_cache()).set(key, value.model_dump_json(), ex=ttl_seconds)
    except RedisError as error:
        logger.warning("media_tmdb_cache_unwritable", error_type=type(error).__name__)


async def forget_cached(key: str) -> None:
    """Withdraw a prior build verdict before a new attempt."""
    try:
        await (await get_redis_cache()).delete(key)
    except RedisError as error:
        logger.warning("media_tmdb_cache_unwritable", error_type=type(error).__name__)


def _failure_key(key: str) -> str:
    return f"{key}:failed"


async def cached[M: BaseModel](
    key: str,
    model: type[M],
    ttl_for: Callable[[M], int],
    build: Callable[[], Awaitable[M]],
    *,
    accept: Callable[[M], bool] | None = None,
) -> M:
    """The cached answer, else built once across workers and published.

    Args:
        key: The answer's key (family ``media:tmdb``), every dimension of it included.
        model: The cached form.
        ttl_for: How long a built answer is kept.
        build: Asks TMDB.
        accept: Optional check of the cached value against the requested identity.

    Returns:
        The answer.

    Raises:
        TmdbError: The build failed, here or in the worker this call waited for.
    """

    async def published() -> M | None:
        value = await read_cached(key, model)
        return value if value is not None and (accept is None or accept(value)) else None

    async def settled() -> M | _CachedFailure | None:
        value = await published()
        return value if value is not None else await read_cached(_failure_key(key), _CachedFailure)

    hit = await published()
    if hit is not None:
        return hit

    async def build_and_publish() -> M | _CachedFailure:
        # A fresh attempt withdraws an older verdict its waiters could otherwise read.
        await forget_cached(_failure_key(key))
        try:
            value = await build()
        except TmdbError as error:
            failure = _CachedFailure(reason=error.reason, status=error.status)
            await write_cached(_failure_key(key), failure, MEDIA_TMDB_FAILURE_TTL_SECONDS)
            raise
        await write_cached(key, value, ttl_for(value))
        return value

    flight = await run_shared_flight(
        f"{CLAIM_PREFIX}:{key}",
        build=build_and_publish,
        read_shared=published,
        read_settled=settled,
        wait_budget_s=MEDIA_TMDB_SHARED_WAIT_SECONDS,
        owner_liveness=True,
    )
    if isinstance(flight.value, _CachedFailure):
        raise TmdbError(flight.value.reason, flight.value.status)
    return flight.value
