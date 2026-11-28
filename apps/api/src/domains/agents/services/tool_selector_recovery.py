"""Bring a worker's semantic tool selector back after a failed boot (ADR-163 amendment 2026-11-26).

The boot tolerates a failed selector initialisation since 2026-08-15, when a depleted
provider quota made every worker refuse to start. A worker that survives it ranks no
tool: the planner gets no domain scores and the ReAct loop binds by fallback, while
every answer still flows. Nothing tried again, so on 2026-11-25 one refusal at boot
left three workers of four unranked for six hours.

This loop is the half that tolerance lacked. It tries again after a wait that
doubles up to a cap, scaled by a jitter so that workers which failed together do not
retry together, and it ends when the selector is ready, when an attempt shows there
is nothing to make ready, or when the worker stops (a cancellation is never read as
one more failure). Each attempt reads the disk cache first, so a recovery after a
peer built the cache costs no provider call.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable

import structlog

from src.core.constants import SEMANTIC_TOOL_SELECTOR_RETRY_JITTER

logger = structlog.get_logger(__name__)


def _default_jitter() -> float:
    return random.uniform(
        1.0 - SEMANTIC_TOOL_SELECTOR_RETRY_JITTER, 1.0 + SEMANTIC_TOOL_SELECTOR_RETRY_JITTER
    )


async def recover_tool_selector(
    attempt: Callable[[], Awaitable[bool]],
    *,
    first_wait_seconds: float,
    max_wait_seconds: float,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    jitter: Callable[[], float] = _default_jitter,
) -> None:
    """Try to make the selector ready until it is, waiting longer after each failure.

    Started once the boot's own attempt has failed, so the first wait comes first.

    Args:
        attempt: One initialisation; answers whether the selector is ready after it.
        first_wait_seconds: The wait before the first attempt.
        max_wait_seconds: The longest wait between two attempts.
        sleep: The wait itself (a test records it).
        jitter: The factor each wait is scaled by.
    """
    wait = min(first_wait_seconds, max_wait_seconds)
    attempts = 0
    while True:
        await sleep(wait * jitter())
        attempts += 1
        try:
            ready = await attempt()
        except Exception as exc:
            # The resilience boundary IS the recovery: any refusal is tried again.
            next_wait = min(wait * 2, max_wait_seconds)
            logger.warning(
                "semantic_tool_selector_retry_failed",
                attempt=attempts,
                error_type=type(exc).__name__,
                next_wait_seconds=next_wait,
            )
            wait = next_wait
            continue
        if ready:
            logger.info("semantic_tool_selector_recovered", attempts=attempts)
        else:
            logger.warning("semantic_tool_selector_recovery_stopped", attempts=attempts)
        return
