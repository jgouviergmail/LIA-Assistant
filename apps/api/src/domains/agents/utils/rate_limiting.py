"""
Tool rate limiting for LangGraph agents.

Provides decorators and utilities for rate limiting tool invocations to prevent
abuse and protect external APIs (Google Contacts, Gmail, Calendar, etc.).

Architecture (LangGraph v1.0 Best Practices):
    - Per-user rate limits (isolated by user_id)
    - Per-tool rate limits (different limits for different operations)
    - Sliding window algorithm (more accurate than fixed window), ONE window for every
      worker in Redis once the lifespan installs it, each worker's own while Redis
      cannot answer (ADR-017 amendment 2026-12-13)
    - Graceful degradation (a declared failure instead of an exception, ADR-303); a
      refusal says it came before the run, so a planned pure read waits for its slot
      (``rate_regulation``)
    - Metrics integration (track rate limit hits)
    - Configuration via Settings (environment variables)

Usage:
    from src.core.config import settings
    from src.domains.agents.constants import RATE_LIMIT_SCOPE_USER

    @tool
    @rate_limit(
        max_calls=settings.rate_limit_contacts_search_calls,
        window_seconds=settings.rate_limit_contacts_search_window,
        scope=RATE_LIMIT_SCOPE_USER,
    )
    async def search_contacts_tool(query: str, runtime: ToolRuntime) -> str:
        # Tool implementation
        pass
"""

import math
import time
from collections.abc import Callable
from functools import wraps
from typing import Any

import structlog
from langchain.tools import ToolRuntime

from src.core.config import settings as _app_settings
from src.core.field_names import FIELD_REFUSED_BEFORE_RUN, FIELD_RETRY_AFTER_SECONDS
from src.domains.agents.constants import (
    RATE_LIMIT_DEFAULT_READ_WINDOW_SECONDS,
    RATE_LIMIT_SCOPE_USER,
)
from src.domains.agents.context.runtime_context import tool_user_id_str
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.infrastructure.observability.metrics_agents import agent_tool_rate_limit_hits
from src.infrastructure.rate_limiting.tool_window import local_windows, take_slot

logger = structlog.get_logger(__name__)

# Each worker's own windows (per-tool, per-user): the fallback while Redis cannot
# answer, kept by the window module (``infrastructure/rate_limiting/tool_window``).
_rate_limit_tracker = local_windows


def rate_limit(
    max_calls: (
        int | Callable[[], int]
    ) = _app_settings.rate_limit_default_read_calls,  # From settings: 20 calls, or lambda for dynamic
    window_seconds: (
        int | Callable[[], int]
    ) = RATE_LIMIT_DEFAULT_READ_WINDOW_SECONDS,  # From constants: 60 seconds, or lambda
    scope: str = RATE_LIMIT_SCOPE_USER,  # From constants: "user"
) -> Callable:
    """
    Decorator for rate limiting tool invocations.

    Implements sliding window rate limiting with per-user isolation.
    When the limit is reached, the tool does not run and the call returns a
    declared failure instead.

    Args:
        max_calls: Maximum number of calls allowed within the time window.
                  Can be an int or a Callable[[], int] (lambda) for dynamic settings.
                  Default: settings.rate_limit_default_read_calls (20 calls).
                  Example: lambda: get_settings().rate_limit_contacts_search_calls
        window_seconds: Time window in seconds for rate limiting.
                       Can be an int or a Callable[[], int] (lambda) for dynamic settings.
                       Default: RATE_LIMIT_DEFAULT_READ_WINDOW_SECONDS (60 seconds).
                       Example: lambda: get_settings().rate_limit_contacts_search_window
        scope: Rate limit scope - "user" (per-user limits) or "global" (shared across all users).
               Default: RATE_LIMIT_SCOPE_USER ("user", recommended for multi-tenant security).

    Returns:
        Decorator function.

    Usage:
        >>> # Example 1: Static limits (simple)
        >>> @tool
        >>> @rate_limit(max_calls=20, window_seconds=60, scope="user")
        >>> async def search_contacts_tool(query: str, runtime: ToolRuntime) -> str:
        ...     # Tool implementation
        ...     pass
        >>>
        >>> # Example 2: Dynamic limits from settings (recommended)
        >>> @tool
        >>> @rate_limit(
        ...     max_calls=lambda: get_settings().rate_limit_contacts_search_calls,
        ...     window_seconds=lambda: get_settings().rate_limit_contacts_search_window,
        ...     scope="user",
        ... )
        >>> async def search_contacts_tool(query: str, runtime: ToolRuntime) -> str:
        ...     # Tool implementation - limits read from settings at runtime
        ...     pass
        >>>
        >>> # Example 3: Write operations (lower limit)
        >>> @tool
        >>> @rate_limit(max_calls=5, window_seconds=60, scope="user")
        >>> async def send_email_tool(to: str, subject: str, body: str, runtime: ToolRuntime) -> str:
        ...     # Tool implementation
        ...     pass

    Best Practices:
        - Read operations: 10-20 calls/min (search, list, get)
        - Write operations: 5-10 calls/min (create, update, delete)
        - Expensive operations: 1-5 calls/5min (export, bulk operations)
        - Use scope="user" for security (prevents one user from blocking others)

    Refusal:
        When the limit is reached, the call returns ``UnifiedToolOutput.failure``
        with ``error_code=RATE_LIMIT_EXCEEDED`` and the delay in
        ``metadata["retry_after_seconds"]``. A refusal is a failure every reader
        sees (ADR-303): the metrics decorator, the consultation register, the
        ReAct status and its iteration budget, and the pipeline step all read
        ``explicit_success``, to which the JSON string this used to return read
        as a success. Its message is technical English (ADR-256).

    Metrics:
        Tracks rate limit hits via Prometheus metric:
        - agent_tool_rate_limit_hits{tool_name, user_id_hash, scope}

    Note:
        - Every worker counts in ONE Redis sliding window (``tool_rate_limit:{tool}:{scope}``)
          once the lifespan installs it; while Redis cannot answer, each worker counts in
          its own (the bound then holds per worker, never « admit all »)
        - A refusal is marked ``refused_before_run`` with ``retry_after_seconds``: a planned
          pure read waits for its slot (``rate_regulation``, ADR-017 amendment 2026-12-13)
    """

    def decorator(func: Callable) -> Callable:
        tool_name = func.__name__

        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            # Check if rate limiting is globally enabled
            from src.core.config import get_settings

            settings = get_settings()
            if not settings.rate_limit_enabled:
                # Rate limiting disabled - clear tracker and execute tool directly
                # Clear tracker to avoid stale data when re-enabling
                if _rate_limit_tracker:
                    _rate_limit_tracker.clear()
                    logger.debug("rate_limiting_disabled_cleared_tracker")
                return await func(*args, **kwargs)

            # Resolve max_calls and window_seconds if they are callables (lambda pattern)
            # This allows dynamic reading from settings at runtime
            resolved_max_calls = max_calls() if callable(max_calls) else max_calls
            resolved_window_seconds = (
                window_seconds() if callable(window_seconds) else window_seconds
            )

            # Extract runtime parameter (should be in kwargs with ToolRuntime pattern)
            runtime: ToolRuntime | None = kwargs.get("runtime")

            if not runtime:
                # If runtime not available, skip rate limiting (fail open for compatibility)
                logger.warning(
                    "rate_limit_no_runtime",
                    tool_name=tool_name,
                    message="ToolRuntime not found, skipping rate limit check",
                )
                return await func(*args, **kwargs)

            # Extract user_id from runtime.config
            user_id = tool_user_id_str(runtime)

            if not user_id:
                # If user_id not available, skip rate limiting (fail open)
                logger.warning(
                    "rate_limit_no_user_id",
                    tool_name=tool_name,
                    message="user_id not found in config, skipping rate limit check",
                )
                return await func(*args, **kwargs)

            # Determine rate limit key based on scope
            if scope == "user":
                limit_key = (tool_name, str(user_id))
            else:  # global scope
                limit_key = (tool_name, "__global__")

            # Get current timestamp
            now = time.time()

            wait = await take_slot(limit_key, resolved_max_calls, resolved_window_seconds, now)
            if wait is not None:
                retry_after_seconds = math.ceil(wait) + 1

                # Track rate limit hit in metrics
                user_id_hash = str(hash(str(user_id)))[:8]
                agent_tool_rate_limit_hits.labels(
                    tool_name=tool_name,
                    user_id_hash=user_id_hash,
                    scope=scope,
                ).inc()

                # Information, not a warning: a planned read is re-run once the
                # window frees a slot (``rate_regulation``); the counter keeps the hits.
                logger.info(
                    "rate_limit_exceeded",
                    tool_name=tool_name,
                    user_id_preview=str(user_id)[:8],
                    max_calls=resolved_max_calls,
                    window_seconds=resolved_window_seconds,
                    retry_after_seconds=retry_after_seconds,
                    scope=scope,
                )

                return _refusal(
                    tool_name=tool_name,
                    max_calls=resolved_max_calls,
                    window_seconds=resolved_window_seconds,
                    retry_after_seconds=retry_after_seconds,
                    scope=scope,
                )

            # Admitted (and counted by the window): execute the tool
            return await func(*args, **kwargs)

        return wrapper

    return decorator


def _refusal(
    *,
    tool_name: str,
    max_calls: int,
    window_seconds: int,
    retry_after_seconds: int,
    scope: str,
) -> UnifiedToolOutput:
    """The failure a refused call returns: the facts the model can act on.

    No argument changes a refusal before the delay — the limit counts calls per
    tool, not per target — so the message says so rather than leave the model
    to retry with other arguments.

    Args:
        tool_name: The refused tool.
        max_calls: Calls the window allows.
        window_seconds: The sliding window, in seconds.
        retry_after_seconds: Seconds until the oldest counted call leaves it.
        scope: ``user`` (this account's own budget) or ``global`` (shared).

    Returns:
        A ``RATE_LIMIT_EXCEEDED`` failure carrying the delay in its metadata.
    """
    holder = "this account" if scope == RATE_LIMIT_SCOPE_USER else "this instance"
    return UnifiedToolOutput.failure(
        message=(
            f"Rate limit reached for {tool_name} (at most {max_calls} per "
            f"{window_seconds} s for {holder}). Every call to it is refused for the "
            f"next {retry_after_seconds} s, whatever its arguments."
        ),
        error_code=ToolErrorCode.RATE_LIMIT_EXCEEDED,
        metadata={
            # Refused before the tool ran: re-running it cannot repeat an act.
            FIELD_REFUSED_BEFORE_RUN: True,
            FIELD_RETRY_AFTER_SECONDS: retry_after_seconds,
            "max_calls": max_calls,
            "window_seconds": window_seconds,
            "scope": scope,
        },
    )


def get_rate_limit_status(tool_name: str, user_id: str) -> dict[str, Any]:
    """
    Get the status of THIS worker's own window for a tool and user.

    The window every worker shares lives in Redis (``tool_window.redis_window``); this one counts
    only the calls this worker admitted while Redis could not answer.

    Args:
        tool_name: Name of the tool to check.
        user_id: User ID to check.

    Returns:
        Dictionary with rate limit status:
        {
            "calls_in_window": 7,
            "oldest_call_age_seconds": 45,
            "call_timestamps": [1234567890.0, 1234567900.0, ...]
        }

    Example:
        >>> status = get_rate_limit_status("search_contacts_tool", user_id)
        >>> print(f"User has made {status['calls_in_window']} calls")
    """
    limit_key = (tool_name, str(user_id))
    call_history = _rate_limit_tracker.get(limit_key, [])

    now = time.time()
    oldest_call_age = (now - call_history[0]) if call_history else 0

    return {
        "calls_in_window": len(call_history),
        "oldest_call_age_seconds": int(oldest_call_age),
        "call_timestamps": call_history,
    }


def reset_rate_limits(tool_name: str | None = None, user_id: str | None = None) -> None:
    """
    Reset THIS worker's own windows (the fallback while Redis cannot answer).

    The shared window in Redis is untouched: its keys expire with their window.

    Args:
        tool_name: Optional tool name to reset (if None, resets all tools).
        user_id: Optional user ID to reset (if None, resets all users).

    Examples:
        >>> # Reset all rate limits
        >>> reset_rate_limits()
        >>>
        >>> # Reset rate limits for specific tool
        >>> reset_rate_limits(tool_name="search_contacts_tool")
        >>>
        >>> # Reset rate limits for specific user
        >>> reset_rate_limits(user_id="123e4567-e89b-12d3-a456-426614174000")
        >>>
        >>> # Reset rate limits for specific tool + user
        >>> reset_rate_limits(tool_name="search_contacts_tool", user_id="123...")

    Warning:
        This function is intended for debugging and admin operations only.
        Do not expose this function to end users.
    """
    if tool_name is None and user_id is None:
        # Reset all rate limits
        _rate_limit_tracker.clear()
        logger.info("rate_limits_reset_all")

    elif tool_name and user_id:
        # Reset specific tool + user
        limit_key = (tool_name, str(user_id))
        if limit_key in _rate_limit_tracker:
            del _rate_limit_tracker[limit_key]
            logger.info("rate_limit_reset", tool_name=tool_name, user_id_preview=str(user_id)[:8])

    elif tool_name:
        # Reset all users for specific tool
        keys_to_delete = [key for key in _rate_limit_tracker.keys() if key[0] == tool_name]
        for key in keys_to_delete:
            del _rate_limit_tracker[key]
        logger.info("rate_limits_reset_tool", tool_name=tool_name, count=len(keys_to_delete))

    elif user_id:
        # Reset all tools for specific user
        user_id_str = str(user_id)
        keys_to_delete = [key for key in _rate_limit_tracker.keys() if key[1] == user_id_str]
        for key in keys_to_delete:
            del _rate_limit_tracker[key]
        logger.info(
            "rate_limits_reset_user", user_id_preview=user_id_str[:8], count=len(keys_to_delete)
        )


__all__ = [
    "get_rate_limit_status",
    "rate_limit",
    "reset_rate_limits",
]
