"""The window a tool's ``@rate_limit`` counts in (ADR-017 amendment 2026-12-13).

ONE sliding window for every worker, in Redis, once the lifespan installs it
(``startup/caches.init_redis``) and until it closes Redis (``startup/shutdown``);
each worker's own while Redis cannot answer, never « admit everything ».

The window knows nothing of tools: it counts calls under a key and answers when
the next slot frees. Kept apart from the decorator (``domains/agents/utils/
rate_limiting.py``), which imports the tools package: the lifespan installs the
window without entering that package's import cycle.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Awaitable, Callable

import structlog
from redis.exceptions import RedisError

from src.core.constants import REDIS_KEY_TOOL_RATE_LIMIT_PREFIX
from src.infrastructure.rate_limiting.redis_limiter import get_rate_limiter

logger = structlog.get_logger(__name__)

#: Admits a call into a window (None) or says how long until a slot frees (seconds).
SlotWindow = Callable[[str, int, int], Awaitable[float | None]]

#: Each worker's own windows, per (tool, account or ``__global__``): the fallback
#: while Redis cannot answer, and the only window outside the application.
local_windows: dict[tuple[str, str], list[float]] = defaultdict(list)

#: The window every worker shares, installed by the application once Redis is up;
#: ``None`` outside it (tests, scripts): each worker's own.
_shared_window: SlotWindow | None = None


def use_shared_window(window: SlotWindow | None) -> None:
    """Install the window every worker shares; ``None`` restores each worker's own.

    ADR-017 decided a Redis sliding window with a local fallback; the tools kept a
    window per worker, four in production, emptied at each restart: the bound a
    manifest states was not the bound applied (ADR-017 amendment 2026-12-13).

    Args:
        window: Admits a call or says how long until a slot frees.
    """
    global _shared_window
    _shared_window = window


async def redis_window(key: str, max_calls: int, window_seconds: int) -> float | None:
    """The window every worker shares: the deployment's Redis sliding window.

    Args:
        key: The window's key.
        max_calls: Calls the window admits.
        window_seconds: The sliding window, in seconds.

    Returns:
        None when admitted; else the seconds to wait.

    Raises:
        RedisError: When Redis cannot answer (the caller falls back to its own window).
    """
    limiter = await get_rate_limiter()
    return await limiter.acquire_slot(key, max_calls, window_seconds)


async def take_slot(
    limit_key: tuple[str, str], max_calls: int, window_seconds: int, now: float
) -> float | None:
    """Admit a call, counting it, or say how long until its window frees a slot.

    The shared window first; on a Redis failure, this worker's own (never "admit
    everything": the bound holds per worker while Redis is away).

    Args:
        limit_key: ``(tool name, account id or __global__)``.
        max_calls: Calls the window admits.
        window_seconds: The sliding window, in seconds.
        now: The instant of the call.

    Returns:
        None when admitted; else the seconds to wait.
    """
    if _shared_window is not None:
        try:
            return await _shared_window(
                f"{REDIS_KEY_TOOL_RATE_LIMIT_PREFIX}{limit_key[0]}:{limit_key[1]}",
                max_calls,
                window_seconds,
            )
        except RedisError as error:
            logger.warning(
                "tool_rate_limit_shared_window_unavailable", error_type=type(error).__name__
            )
    call_history = local_windows[limit_key]
    call_history[:] = [ts for ts in call_history if ts > now - window_seconds]
    if len(call_history) >= max_calls:
        return max(0.0, window_seconds - (now - call_history[0]))
    call_history.append(now)
    return None
