"""Wait for what a browser action set off before the page is read again.

Ported from Playwright MCP's ``waitForCompletion`` (https://github.com/microsoft/playwright-mcp,
Apache License 2.0, Copyright (c) Microsoft Corporation). An action is followed by a short pause
that lets it start its requests or its navigation; a navigation of the main frame is then awaited
to its ``load``, and the requests the action started to their answers, each bounded by a setting;
the pause again lets the page render what came back. Requests the page started before the action
(a long poll, a beacon) are not the action's and are never awaited.

Measured on the corpus SPA page (2026-12-06): the result appears 1.2 s after the click, where the
former wait (``domcontentloaded``, already reached) read the page 0.05 s after it, before the result.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import TYPE_CHECKING

from src.core.config import settings

if TYPE_CHECKING:
    from playwright.async_api import Frame, Page, Request


class _ActionTraffic:
    """What one action set off on a page: its requests in flight, and whether it navigated."""

    def __init__(self, page: Page) -> None:
        self._page = page
        self._pending: set[Request] = set()
        self.quiet = asyncio.Event()
        self.quiet.set()
        self.navigated = False

    def __enter__(self) -> _ActionTraffic:
        self._page.on("request", self._started)
        self._page.on("requestfinished", self._settled)
        self._page.on("requestfailed", self._settled)
        self._page.on("framenavigated", self._frame_navigated)
        return self

    def __exit__(self, *_exc: object) -> None:
        self._page.remove_listener("request", self._started)
        self._page.remove_listener("requestfinished", self._settled)
        self._page.remove_listener("requestfailed", self._settled)
        self._page.remove_listener("framenavigated", self._frame_navigated)

    @property
    def requested(self) -> bool:
        return not self.quiet.is_set()

    def _started(self, request: Request) -> None:
        self._pending.add(request)
        self.quiet.clear()

    def _settled(self, request: Request) -> None:
        self._pending.discard(request)
        if not self._pending:
            self.quiet.set()

    def _frame_navigated(self, frame: Frame) -> None:
        if frame.parent_frame is None:
            self.navigated = True


async def run_to_completion(
    page: Page,
    action: Callable[[], Awaitable[object]],
    *,
    interrupt: asyncio.Event | None = None,
) -> None:
    """Run ``action`` on ``page``, then wait, bounded, for what it set off.

    Args:
        page: The page the action works on.
        action: The action itself (a click, an input, a key).
        interrupt: Set when the page opens a dialog. A dialog blocks the page, so the action
            cannot end before someone answers it: the wait for the action stops there and
            the caller shows the dialog instead (Playwright MCP's « modal state »).
    """
    settle = settings.browser_action_settle_ms / 1000
    with _ActionTraffic(page) as traffic:
        if not await _ended(action(), interrupt):
            return
        await asyncio.sleep(settle)
        if not (traffic.navigated or traffic.requested):
            return
        if traffic.navigated:
            await settle_navigation(page)
        else:
            with suppress(TimeoutError):
                await asyncio.wait_for(
                    traffic.quiet.wait(), timeout=settings.browser_action_requests_wait_seconds
                )
        await asyncio.sleep(settle)


async def _ended(action: Awaitable[object], interrupt: asyncio.Event | None) -> bool:
    """Await ``action``; False when ``interrupt`` came first (the action is then cancelled)."""
    if interrupt is None:
        await action
        return True
    acting = asyncio.ensure_future(action)
    waking = asyncio.ensure_future(interrupt.wait())
    try:
        await asyncio.wait({acting, waking}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        waking.cancel()
    if acting.done():
        acting.result()  # an action that failed fails the step
        return True
    acting.cancel()
    try:
        await acting
    except asyncio.CancelledError:
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            raise  # our caller is being cancelled, not only the action
    return False


async def settle_navigation(page: Page) -> None:
    """Wait for a navigation's ``load``, then for a quiet network, each bounded.

    A page that never goes quiet (a long poll, a beacon) is read at the cap: measured on 9
    real pages, the network went quiet 0.7 to 4.2 s after the document.

    Args:
        page: The page whose main frame navigated.
    """
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError

    with suppress(PlaywrightTimeoutError):
        await page.wait_for_load_state(
            "load", timeout=settings.browser_page_load_timeout_seconds * 1000
        )
    with suppress(PlaywrightTimeoutError):
        await page.wait_for_load_state(
            "networkidle", timeout=settings.browser_networkidle_wait_seconds * 1000
        )


__all__ = ["run_to_completion", "settle_navigation"]
