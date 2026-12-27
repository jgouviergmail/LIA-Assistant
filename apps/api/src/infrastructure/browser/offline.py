"""A context that reaches nothing, lent by the pool (ADR-370 amendment 2026-12-24).

A page LIA wrote is run before it is shown, and it is run in the browser the worker
already has: one driver, one connection, their health and their relaunch are the pool's.
What the pool lends for it is a context of its own, which shares nothing with a session:

- **nothing leaves it**: opened offline, every request and every socket refused by the
  context itself. The page's own policy already names no host; this holds whatever a page
  manages to say;
- **counted**: one worker lends ``browser_offline_max_concurrent_runs`` at a time, a run
  past that waits for its place; the browser is never stopped as unused under a run, and
  a run starts the maintenance that stops it once nobody uses it;
- **closed**: when its run ends, fails or is cancelled. A worker killed mid-run closes
  nothing, and the browser service keeps its contexts (ADR-059 amendment (i)): the context
  carries the instant its run may last until, and whichever worker's sweep finds it past
  that instant closes it (``handover.close_orphans``).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Protocol

import structlog

from src.core.config import settings
from src.core.constants import BROWSER_OFFLINE_RUN_GRACE_SECONDS
from src.infrastructure.browser import handover

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Route, WebSocketRoute

logger = structlog.get_logger(__name__)


async def _refuse(route: Route) -> None:
    """Nothing leaves a context that reaches nothing."""
    await route.abort("blockedbyclient")


async def _refuse_socket(socket: WebSocketRoute) -> None:
    """Nor does a socket: closed before its handshake, as a policy violation."""
    await socket.close(code=1008)


async def _closed(context: BrowserContext) -> None:
    """Close a lent context; one that will not close fails no run, its mark has it swept."""
    try:
        await context.close()
    except Exception as error:
        logger.warning("browser_offline_context_close_failed", error_type=type(error).__name__)


class _OfflineHost(Protocol):
    """What a pool offers a run that reaches nothing: its browser, its lock, its counts."""

    _browser: Browser | None
    _lock: asyncio.Lock
    _offline_runs: int
    _offline_gate: asyncio.Semaphore | None

    async def _ensure_browser_locked(self) -> None: ...

    def _ensure_maintenance(self) -> None: ...


class PoolOfflineRuns:
    """How a pool lends a context that reaches nothing."""

    #: The runs in flight: the browser is never stopped as unused under one.
    _offline_runs: int = 0
    #: One worker's places, made at the first run.
    _offline_gate: asyncio.Semaphore | None = None

    @asynccontextmanager
    async def offline_context(
        self: _OfflineHost, *, width: int, height: int, run_seconds: float
    ) -> AsyncIterator[BrowserContext]:
        """Lend a context with no network for one run, and close it when the run ends.

        Args:
            width: Width of the screen the run looks at, in CSS pixels.
            height: Its height.
            run_seconds: The run's own budget: past it and a grace, the context is one
                whose worker died, and any worker's sweep closes it.

        Yields:
            The context, marked, every request and every socket of it refused.

        Raises:
            BrowserRefusal: ``UNHEALTHY`` when the browser is down and cannot come back yet.
        """
        if self._offline_gate is None:
            self._offline_gate = asyncio.Semaphore(settings.browser_offline_max_concurrent_runs)
        async with self._offline_gate:
            self._offline_runs += 1
            context: BrowserContext | None = None
            try:
                async with self._lock:
                    await self._ensure_browser_locked()
                    assert self._browser is not None
                    context = await self._browser.new_context(
                        offline=True,
                        java_script_enabled=True,
                        service_workers="block",
                        accept_downloads=False,
                        viewport={"width": width, "height": height},
                    )
                    self._ensure_maintenance()
                await handover.mark_run(context, run_seconds + BROWSER_OFFLINE_RUN_GRACE_SECONDS)
                await context.route("**/*", _refuse)
                await context.route_web_socket(lambda _url: True, _refuse_socket)
                yield context
            finally:
                self._offline_runs -= 1
                if context is not None:
                    await _closed(context)


__all__ = ["PoolOfflineRuns"]
