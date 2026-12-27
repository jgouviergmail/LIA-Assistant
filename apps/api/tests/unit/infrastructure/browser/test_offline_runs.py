"""A context that reaches nothing, lent by the pool for a run (ADR-370 amendment 2026-12-24).

A page LIA wrote is run before it is shown, in the worker's own browser. The pool lends a
context with no network for it: counted, never stopped under a run, closed when the run
ends — and closed by whichever worker finds it once its run can no longer be alive, since
the browser service keeps the contexts of a worker that died (ADR-059 amendment (i)).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from prometheus_client import REGISTRY

from src.core.config import settings
from src.core.constants import (
    BROWSER_OFFLINE_MARK_COOKIE,
    BROWSER_OFFLINE_RUN_GRACE_SECONDS,
    BROWSER_SCOPE_MARK_COOKIE,
    BROWSER_SCOPE_MARK_DOMAIN,
)
from src.infrastructure.browser import handover
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool

pytestmark = pytest.mark.unit

NOW = 1_800_000_000.0


class FakeContext:
    """A browser context as the pool and the sweep use one."""

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        self.options = options or {}
        self.cookies_held: dict[str, str] = {}
        self.refused: list[str] = []
        self.sockets_refused = 0
        self.closed = False
        self.fail_close = False

    async def add_cookies(self, cookies: list[dict[str, str]]) -> None:
        for cookie in cookies:
            assert cookie["domain"] == BROWSER_SCOPE_MARK_DOMAIN
            self.cookies_held[cookie["name"]] = cookie["value"]

    async def cookies(self, _url: str) -> list[dict[str, str]]:
        return [{"name": name, "value": value} for name, value in self.cookies_held.items()]

    async def route(self, pattern: str, _handler: Callable[..., Awaitable[None]]) -> None:
        self.refused.append(pattern)

    async def route_web_socket(self, _matcher: object, _handler: object) -> None:
        self.sockets_refused += 1

    async def close(self) -> None:
        if self.fail_close:
            raise OSError("the browser went away")
        self.closed = True


class FakeBrowser:
    """A connected browser that opens fake contexts."""

    def __init__(self) -> None:
        self.contexts: list[FakeContext] = []
        self.closed = False
        self.version = "156.0.0.0"

    def is_connected(self) -> bool:
        return not self.closed

    async def new_context(self, **options: Any) -> FakeContext:
        context = FakeContext(options)
        self.contexts.append(context)
        return context

    async def close(self) -> None:
        self.closed = True


def _pool(monkeypatch: pytest.MonkeyPatch) -> tuple[BrowserPool, FakeBrowser]:
    pool, browser = BrowserPool(), FakeBrowser()
    pool._browser = browser  # type: ignore[assignment]
    pool._healthy = True
    # No maintenance loop in a unit test: its own tests drive the sweep.
    monkeypatch.setattr(pool, "_ensure_maintenance", lambda: None)
    monkeypatch.setattr(handover, "_now", lambda: NOW)
    return pool, browser


def _events(event: str) -> float:
    return REGISTRY.get_sample_value("browser_pool_events_total", {"event": event}) or 0.0


async def _no_live_scope() -> frozenset[str]:
    return frozenset()


class TestTheLentContext:
    async def test_it_reaches_nothing_and_says_until_when_its_run_may_last(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool, browser = _pool(monkeypatch)

        async with pool.offline_context(width=390, height=844, run_seconds=20.0) as context:
            (opened,) = browser.contexts
            assert context is opened
            assert opened.options["offline"] is True
            assert opened.options["service_workers"] == "block"
            assert opened.options["accept_downloads"] is False
            assert opened.options["viewport"] == {"width": 390, "height": 844}
            # Every request and every socket is refused by the context itself.
            assert opened.refused == ["**/*"]
            assert opened.sockets_refused == 1
            until = float(opened.cookies_held[BROWSER_OFFLINE_MARK_COOKIE])
            assert until == NOW + 20.0 + BROWSER_OFFLINE_RUN_GRACE_SECONDS
            assert BROWSER_SCOPE_MARK_COOKIE not in opened.cookies_held
            assert not opened.closed

        assert opened.closed

    async def test_it_is_closed_when_its_run_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        pool, browser = _pool(monkeypatch)

        with pytest.raises(RuntimeError):
            async with pool.offline_context(width=390, height=844, run_seconds=5.0):
                raise RuntimeError("the run broke")

        assert browser.contexts[0].closed
        assert pool._offline_runs == 0

    async def test_it_is_closed_when_its_run_is_cancelled(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool, browser = _pool(monkeypatch)
        inside = asyncio.Event()

        async def run() -> None:
            async with pool.offline_context(width=390, height=844, run_seconds=5.0):
                inside.set()
                await asyncio.Event().wait()

        running = asyncio.create_task(run())
        await asyncio.wait_for(inside.wait(), 1)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running

        assert browser.contexts[0].closed
        assert pool._offline_runs == 0

    async def test_a_context_that_will_not_close_fails_no_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Its mark has it closed by a sweep once its run can no longer be alive.
        pool, browser = _pool(monkeypatch)

        async with pool.offline_context(width=390, height=844, run_seconds=5.0) as context:
            context.fail_close = True  # type: ignore[attr-defined]

        assert not browser.contexts[0].closed
        assert pool._offline_runs == 0

    async def test_a_pool_that_cannot_browse_lends_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool, browser = _pool(monkeypatch)
        pool._closing = True

        with pytest.raises(BrowserRefusal) as refused:
            async with pool.offline_context(width=390, height=844, run_seconds=5.0):
                pytest.fail("no context may be lent")

        assert refused.value.reason is BrowserRefusalReason.UNHEALTHY
        assert browser.contexts == []
        assert pool._offline_runs == 0

    async def test_one_worker_lends_as_many_at_a_time_as_its_setting_says(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool, browser = _pool(monkeypatch)
        monkeypatch.setattr(settings, "browser_offline_max_concurrent_runs", 1)
        first_in, release = asyncio.Event(), asyncio.Event()

        async def run(entered: asyncio.Event) -> None:
            async with pool.offline_context(width=390, height=844, run_seconds=5.0):
                entered.set()
                await release.wait()

        second_in = asyncio.Event()
        first = asyncio.create_task(run(first_in))
        await asyncio.wait_for(first_in.wait(), 1)
        second = asyncio.create_task(run(second_in))
        await asyncio.sleep(0.05)

        assert len(browser.contexts) == 1, "the second run waits for its place"
        assert not second_in.is_set()

        release.set()
        await asyncio.wait_for(asyncio.gather(first, second), 1)
        assert len(browser.contexts) == 2
        assert all(context.closed for context in browser.contexts)

    async def test_a_browser_nobody_uses_is_not_stopped_under_a_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool, browser = _pool(monkeypatch)

        async with pool.offline_context(width=390, height=844, run_seconds=5.0):
            await pool.stop_unused()
            assert not browser.closed
            assert pool._browser is browser

        await pool.stop_unused()
        assert browser.closed

    async def test_lending_starts_the_maintenance_that_stops_an_unused_browser(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool, _browser = _pool(monkeypatch)
        started: list[bool] = []
        monkeypatch.setattr(pool, "_ensure_maintenance", lambda: started.append(True))

        async with pool.offline_context(width=390, height=844, run_seconds=5.0):
            pass

        assert started == [True]


class TestTheSweep:
    async def _context(self, name: str, value: str) -> FakeContext:
        context = FakeContext()
        await context.add_cookies(
            [{"name": name, "value": value, "domain": BROWSER_SCOPE_MARK_DOMAIN, "path": "/"}]
        )
        return context

    async def test_a_run_that_may_still_be_alive_is_left_alone(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(handover, "_now", lambda: NOW)
        browser = FakeBrowser()
        browser.contexts = [await self._context(BROWSER_OFFLINE_MARK_COOKIE, str(NOW + 1))]

        closed = await handover.close_orphans(browser, [], _no_live_scope)  # type: ignore[arg-type]

        assert closed == 0
        assert not browser.contexts[0].closed

    async def test_a_run_past_its_instant_is_closed_by_whoever_finds_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(handover, "_now", lambda: NOW)
        browser = FakeBrowser()
        browser.contexts = [await self._context(BROWSER_OFFLINE_MARK_COOKIE, str(NOW - 1))]

        closed = await handover.close_orphans(browser, [], _no_live_scope)  # type: ignore[arg-type]

        assert closed == 1
        assert browser.contexts[0].closed

    @pytest.mark.parametrize("mark", ["soon", "", "nan", "inf", "-inf"])
    async def test_a_mark_nobody_can_read_as_an_instant_is_past(
        self, monkeypatch: pytest.MonkeyPatch, mark: str
    ) -> None:
        # Nothing says its run may still be alive: a context kept on a doubt lives forever.
        monkeypatch.setattr(handover, "_now", lambda: NOW)
        browser = FakeBrowser()
        browser.contexts = [await self._context(BROWSER_OFFLINE_MARK_COOKIE, mark)]

        assert await handover.close_orphans(browser, [], _no_live_scope) == 1  # type: ignore[arg-type]

    async def test_a_session_s_context_is_swept_as_before(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(handover, "_now", lambda: NOW)
        browser = FakeBrowser()
        named = await self._context(BROWSER_SCOPE_MARK_COOKIE, "scope-a")
        orphan = await self._context(BROWSER_SCOPE_MARK_COOKIE, "scope-b")
        unmarked = FakeContext()
        browser.contexts = [named, orphan, unmarked]

        async def live() -> frozenset[str]:
            return frozenset({"scope-a"})

        closed = await handover.close_orphans(browser, [], live)  # type: ignore[arg-type]

        assert closed == 1
        assert (named.closed, orphan.closed, unmarked.closed) == (False, True, False)

    async def test_the_pool_counts_what_its_sweep_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pool, browser = _pool(monkeypatch)
        browser.contexts = [await self._context(BROWSER_OFFLINE_MARK_COOKIE, str(NOW - 60))]
        before = _events("orphan_closed")

        await pool._close_orphans()

        assert browser.contexts[0].closed
        assert _events("orphan_closed") == before + 1
