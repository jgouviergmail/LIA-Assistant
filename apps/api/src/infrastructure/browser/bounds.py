"""Every page call the browser makes is bounded: a renderer that stops answering never holds a turn.

Playwright bounds its actions by their own ``timeout``; a call that has none (``count``,
``title``, a key press, an evaluation) would wait for a frozen renderer forever. Measured
2026-12-06: a page looping in its main thread held such a call past 25 s.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable

from src.core.config import settings


def action_timeout_ms() -> float:
    """The action timeout, as Playwright counts it."""
    return settings.browser_action_timeout_seconds * 1000


async def bounded[T](call: Awaitable[T]) -> T:
    """Await a page call no longer than the action timeout.

    Args:
        call: The page call.

    Returns:
        What it returned.

    Raises:
        TimeoutError: The page did not answer within ``BROWSER_ACTION_TIMEOUT_SECONDS``.
    """
    return await asyncio.wait_for(call, timeout=settings.browser_action_timeout_seconds)


__all__ = ["action_timeout_ms", "bounded"]
