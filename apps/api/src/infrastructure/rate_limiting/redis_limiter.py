"""
Redis-based distributed rate limiter using sliding window algorithm.

This module provides a distributed rate limiter that works across multiple
application instances using Redis as a central coordination point.

Key Features:
- Sliding window algorithm for smooth rate limiting
- Atomic operations using Lua scripts (no race conditions)
- Configurable limits per key
- Support for horizontal scaling

Phase: PHASE 2.4 - Distributed Redis Rate Limiting
Created: 2025-11-20
"""

import asyncio
import time
import uuid

import structlog
from redis.asyncio import Redis
from redis.exceptions import MaxConnectionsError, NoScriptError, RedisError

from src.infrastructure.observability.metrics_redis import (
    extract_key_prefix,
    redis_lua_script_executions_total,
    redis_rate_limit_allows_total,
    redis_rate_limit_check_duration_seconds,
    redis_rate_limit_errors_total,
    redis_rate_limit_hits_total,
)
from src.infrastructure.observability.series_at_zero import export_at_zero

logger = structlog.get_logger(__name__)

# The errors are labelled by class name; RedisConnectionPoolExhaustion reads the pool's
# own from its first occurrence (ADR-119).
export_at_zero(redis_rate_limit_errors_total, error_type=(MaxConnectionsError.__name__,))


# Lua script for atomic sliding window rate limiting
# This script implements a sliding window counter using sorted sets
SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]
local max_calls = tonumber(ARGV[1])
local window_seconds = tonumber(ARGV[2])
local current_time = tonumber(ARGV[3])
local request_id = ARGV[4]

-- Remove old entries outside the window
local window_start = current_time - window_seconds
redis.call('ZREMRANGEBYSCORE', key, '-inf', window_start)

-- Count current requests in window
local current_count = redis.call('ZCARD', key)

-- Check if we can allow this request
if current_count < max_calls then
    -- Add this request to the sorted set with current timestamp as score
    redis.call('ZADD', key, current_time, request_id)
    -- Set expiration to window + buffer
    redis.call('EXPIRE', key, window_seconds + 10)
    return 1  -- Request allowed
else
    return 0  -- Request denied (rate limit exceeded)
end
"""


# The same sliding window, answering WHEN a refused caller may come back: "ok" when the
# call is admitted (and counted), else the seconds until the oldest counted call leaves
# the window (ADR-017 amendment 2026-12-13: a tool's window regulates a planned read).
SLIDING_WINDOW_SLOT_SCRIPT = """
local key = KEYS[1]
local max_calls = tonumber(ARGV[1])
local window_seconds = tonumber(ARGV[2])
local current_time = tonumber(ARGV[3])
local request_id = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, '-inf', current_time - window_seconds)
if redis.call('ZCARD', key) < max_calls then
    redis.call('ZADD', key, current_time, request_id)
    redis.call('EXPIRE', key, window_seconds + 10)
    return 'ok'
end
local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
return tostring(tonumber(oldest[2]) + window_seconds - current_time)
"""


class RedisRateLimiter:
    """
    Distributed rate limiter using Redis sliding window algorithm.

    This implementation uses a Lua script to ensure atomicity of rate limit
    checks and updates, preventing race conditions in distributed environments.

    The sliding window algorithm provides smoother rate limiting compared to
    fixed windows by tracking individual request timestamps.

    Example:
        ```python
        limiter = RedisRateLimiter(redis_client)

        # Allow 20 calls per 60 seconds
        allowed = await limiter.acquire(
            key="user:123:contacts_search",
            max_calls=20,
            window_seconds=60
        )

        if not allowed:
            raise RateLimitExceeded()
        ```

    Attributes:
        redis: Async Redis client for distributed coordination
        script_sha: SHA hash of the Lua script (loaded once)
    """

    def __init__(self, redis: Redis):
        """
        Initialize the rate limiter.

        Args:
            redis: Async Redis client instance
        """
        self.redis = redis
        self.script_sha: str | None = None
        self._slot_script_sha: str | None = None
        self._script_load_lock = asyncio.Lock()

    async def _ensure_script_loaded(self) -> str:
        """
        Ensure the Lua script is loaded into Redis.

        The script is loaded once and cached by SHA hash for subsequent calls.
        This is more efficient than sending the full script with each request.

        Returns:
            SHA hash of the loaded script

        Raises:
            RedisError: If script loading fails
        """
        if self.script_sha is not None:
            return self.script_sha

        async with self._script_load_lock:
            # Double-check after acquiring lock
            if self.script_sha is not None:
                return self.script_sha

            try:
                self.script_sha = await self.redis.script_load(SLIDING_WINDOW_SCRIPT)
                logger.debug(
                    "rate_limit_script_loaded",
                    script_sha=self.script_sha,
                )
                return self.script_sha
            except RedisError as e:
                logger.error(
                    "rate_limit_script_load_failed",
                    error=str(e),
                )
                raise

    async def acquire(
        self,
        key: str,
        max_calls: int,
        window_seconds: int,
        *,
        fail_open: bool = True,
    ) -> bool:
        """
        Attempt to acquire a rate limit token.

        This method checks if the request is within the allowed rate limit
        and atomically updates the request counter if allowed.

        Metrics tracked:
        - redis_rate_limit_check_duration_seconds: Duration of check
        - redis_rate_limit_allows_total: Accepted requests counter
        - redis_rate_limit_hits_total: Rejected requests counter
        - redis_lua_script_executions_total: Script execution status
        - redis_rate_limit_errors_total: Error counter by type

        Args:
            key: Unique identifier for this rate limit bucket
                 (e.g., "user:123:contacts_search", "api:gmail:send")
            max_calls: Maximum number of calls allowed in the window
            window_seconds: Time window in seconds

        Returns:
            True if request is allowed (within rate limit)
            False if request should be denied (rate limit exceeded)

        Raises:
            RedisError: If Redis operations fail (should be handled by caller)

        Example:
            ```python
            # Rate limit: 20 requests per minute for user's contact searches
            allowed = await limiter.acquire(
                key=f"user:{user_id}:contacts_search",
                max_calls=20,
                window_seconds=60,
            )
            ```
        """
        # Extract key prefix for metrics (avoid high cardinality)
        key_prefix = extract_key_prefix(key)

        # Track check duration
        start_time = time.perf_counter()

        try:
            # Ensure script is loaded
            script_sha = await self._ensure_script_loaded()

            # Unique ZSET member per request: the timestamp alone collides when
            # two acquisitions land in the same microsecond (routine under
            # concurrent processes) — ZADD then OVERWRITES the existing member,
            # ZCARD under-counts, and the limiter admits more than max_calls
            # (measured 23/20 on the multiprocess suite, 2026-08-21). The
            # timestamp stays as a prefix so entries remain human-orderable.
            current_time = time.time()
            request_id = f"{current_time:.6f}:{uuid.uuid4().hex[:12]}"

            script_args = (
                1,  # Number of keys
                key,  # KEYS[1]
                str(max_calls),  # ARGV[1]
                str(window_seconds),  # ARGV[2]
                str(current_time),  # ARGV[3]
                request_id,  # ARGV[4]
            )

            # Execute Lua script atomically
            try:
                raw_result = await self.redis.evalsha(script_sha, *script_args)
            except NoScriptError:
                # Redis script cache was flushed (e.g., Redis restart): the cached
                # SHA is stale. Reload the script once and retry — without this,
                # every subsequent call would fail NOSCRIPT and fail open forever.
                logger.warning(
                    "rate_limit_script_cache_flushed_reloading",
                    key_prefix=key_prefix,
                )
                self.script_sha = None
                script_sha = await self._ensure_script_loaded()
                raw_result = await self.redis.evalsha(script_sha, *script_args)
            result: int = int(raw_result)

            allowed = bool(result)

            # Record check duration
            duration = time.perf_counter() - start_time
            redis_rate_limit_check_duration_seconds.labels(key_prefix=key_prefix).observe(duration)

            # Track decision (allow vs hit)
            if allowed:
                redis_rate_limit_allows_total.labels(key_prefix=key_prefix).inc()
            else:
                redis_rate_limit_hits_total.labels(key_prefix=key_prefix).inc()

            # Track successful Lua script execution
            redis_lua_script_executions_total.labels(
                script_name="sliding_window", status="success"
            ).inc()

            logger.debug(
                "rate_limit_check",
                key=key,
                key_prefix=key_prefix,
                max_calls=max_calls,
                window_seconds=window_seconds,
                allowed=allowed,
                duration_ms=round(duration * 1000, 2),
            )

            return allowed

        except RedisError as e:
            # Record error metrics
            duration = time.perf_counter() - start_time
            redis_rate_limit_check_duration_seconds.labels(key_prefix=key_prefix).observe(duration)

            error_type = type(e).__name__
            redis_rate_limit_errors_total.labels(error_type=error_type).inc()

            redis_lua_script_executions_total.labels(
                script_name="sliding_window", status="error"
            ).inc()

            logger.error(
                "rate_limit_redis_error",
                key=key,
                key_prefix=key_prefix,
                error=str(e),
                error_type=error_type,
                duration_ms=round(duration * 1000, 2),
            )
            if not fail_open:
                raise
            # On Redis failure, fail open (allow request) to prevent blocking
            # This is a trade-off: availability > strict rate limiting
            return True

    async def acquire_slot(self, key: str, max_calls: int, window_seconds: int) -> float | None:
        """Admit a call into the window, or say how long until a slot frees.

        Never fails open: a Redis failure raises, so the caller falls back to a
        window of its own rather than admitting everything.

        Args:
            key: The window's key.
            max_calls: Calls the window admits.
            window_seconds: The sliding window, in seconds.

        Returns:
            None when the call is admitted and counted; else the seconds to wait.

        Raises:
            RedisError: When Redis cannot answer.
        """
        key_prefix = extract_key_prefix(key)
        current_time = time.time()
        args = (
            1,
            key,
            str(max_calls),
            str(window_seconds),
            str(current_time),
            f"{current_time:.6f}:{uuid.uuid4().hex[:12]}",
        )
        try:
            if self._slot_script_sha is None:
                self._slot_script_sha = await self.redis.script_load(SLIDING_WINDOW_SLOT_SCRIPT)
            try:
                raw = await self.redis.evalsha(self._slot_script_sha, *args)
            except NoScriptError:
                self._slot_script_sha = await self.redis.script_load(SLIDING_WINDOW_SLOT_SCRIPT)
                raw = await self.redis.evalsha(self._slot_script_sha, *args)
        except RedisError as error:
            redis_rate_limit_errors_total.labels(error_type=type(error).__name__).inc()
            raise
        answer = raw.decode() if isinstance(raw, bytes) else str(raw)
        if answer == "ok":
            redis_rate_limit_allows_total.labels(key_prefix=key_prefix).inc()
            return None
        redis_rate_limit_hits_total.labels(key_prefix=key_prefix).inc()
        return max(0.0, float(answer))

    async def reset(self, key: str) -> None:
        """
        Reset rate limit counter for a specific key.

        Useful for testing or administrative resets.

        Args:
            key: Rate limit bucket identifier

        Raises:
            RedisError: If Redis operations fail
        """
        try:
            await self.redis.delete(key)
            logger.info(
                "rate_limit_reset",
                key=key,
            )
        except RedisError as e:
            logger.error(
                "rate_limit_reset_failed",
                key=key,
                error=str(e),
            )
            raise

    async def close(self) -> None:
        """
        Close Redis connection.

        Should be called on application shutdown ONLY, and NEVER on the shared
        instance returned by get_rate_limiter(): that instance wraps the
        process-wide cache Redis client (get_redis_cache), so closing it would
        break every cache consumer in the process. As of 2026-07 no code path
        calls this method (verified) — shutdown closes Redis via close_redis().
        """
        if self.redis:
            await self.redis.aclose()
            logger.debug("rate_limiter_closed")


# =============================================================================
# Module-level shared limiter
# =============================================================================
# Creating a RedisRateLimiter per request resets its cached Lua script SHA,
# forcing a SCRIPT LOAD (full script transfer) + EVALSHA on every call — two
# Redis round-trips instead of one on hot paths (auth login, voice, channels,
# health ingest, connector clients). The shared instance keeps the SHA cached;
# the NOSCRIPT reload-and-retry in acquire() keeps it correct across Redis
# restarts and SCRIPT FLUSH.

_shared_limiter: RedisRateLimiter | None = None


async def get_rate_limiter() -> RedisRateLimiter:
    """Get the shared RedisRateLimiter singleton (backed by the cache Redis).

    Self-healing on client lifecycle (AC-010): the limiter caches the Redis
    client for its Lua-script SHA optimization, but after ``close_redis()``
    resets the process client, a stale wrapper would make redis-py lazily
    reconnect into an ORPHANED pool nobody ever closes (the leaked
    Connection/StreamWriter the audit saw after the pytest summary). Rebuild
    the wrapper whenever the underlying client instance changed; while the
    client is stable (the whole process lifetime in production) the instance —
    and its cached script SHA — is reused as before.

    Returns:
        The process-wide RedisRateLimiter instance.
    """
    global _shared_limiter

    from src.infrastructure.cache.redis import get_redis_cache

    redis = await get_redis_cache()
    if _shared_limiter is None or _shared_limiter.redis is not redis:
        # Two concurrent first callers may both build one — benign either way
        # (the loser's instance is dropped before ever caching a SHA).
        _shared_limiter = RedisRateLimiter(redis)

    return _shared_limiter
