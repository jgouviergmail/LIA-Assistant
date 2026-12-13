"""The pool's life on a real Chromium (ADR-059 amendment 2026-12-06 (e)).

A full pool yields its longest-idle session and never a task in progress; a task that
lost its lease acts no more; a browser that died comes back on the next request, one
nobody uses stops and comes back too; a tab whose renderer crashed leaves the tabs; a
session past its navigation limit is recycled between two tasks, on the page it showed.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from uuid import uuid4

import pytest
from prometheus_client import REGISTRY

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool
from tests.helpers.browser_harness import CorpusServer, FakeCoordination

pytestmark = pytest.mark.integration


def _scope() -> BrowserScope:
    return BrowserScope(uuid4(), uuid4())


def _events(event: str) -> float:
    return REGISTRY.get_sample_value("browser_pool_events_total", {"event": event}) or 0.0


async def test_a_full_pool_yields_its_longest_idle_session(
    real_pool: BrowserPool, corpus: CorpusServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "browser_max_concurrent_sessions", 1)
    first = await real_pool.acquire_session(_scope())
    await first.navigate(corpus.public_url("/catalogue"))
    assert first.page is not None
    first_page = first.page
    first.last_activity -= settings.browser_session_yield_after_seconds + 1
    yielded = _events("session_yielded")

    second = await real_pool.acquire_session(_scope())

    assert second is not first
    assert first_page.is_closed()
    assert _events("session_yielded") == yielded + 1


async def test_a_task_in_progress_is_never_yielded(
    real_pool: BrowserPool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "browser_max_concurrent_sessions", 1)
    first = await real_pool.acquire_session(_scope())
    first.last_activity -= settings.browser_session_yield_after_seconds + 1

    async with first.task_lock:
        with pytest.raises(BrowserRefusal) as refused:
            await real_pool.acquire_session(_scope())

    assert refused.value.reason is BrowserRefusalReason.CAPACITY


async def test_a_page_waiting_for_its_person_is_neither_yielded_nor_retired(
    real_pool: BrowserPool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A confirmed act replays on the live page: until the person answers, it keeps its place."""
    monkeypatch.setattr(settings, "browser_max_concurrent_sessions", 1)
    first = await real_pool.acquire_session(_scope())
    first.await_person(settings.browser_commitment_hold_seconds)
    first.last_activity -= settings.browser_session_timeout_seconds + 1

    await real_pool.cleanup_expired()
    with pytest.raises(BrowserRefusal) as refused:
        await real_pool.acquire_session(_scope())
    assert refused.value.reason is BrowserRefusalReason.CAPACITY

    first.await_person(0)  # answered
    second = await real_pool.acquire_session(_scope())
    assert second is not first


async def test_a_task_that_lost_its_lease_acts_no_more(
    real_pool: BrowserPool,
    coordination_stub: FakeCoordination,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "browser_session_yield_after_seconds", 0.3)
    scope = _scope()
    session = await real_pool.acquire_session(scope)

    async with session.task_lock, real_pool.leased(session):
        coordination_stub.taken.add(scope)
        for _ in range(20):
            if session.lost:
                break
            await asyncio.sleep(0.05)
        with pytest.raises(BrowserRefusal) as refused:
            await real_pool.acquire_session(scope)

    assert session.lost
    assert refused.value.reason is BrowserRefusalReason.SESSION_MOVED


async def test_a_browser_that_died_comes_back_on_the_next_request(
    real_pool: BrowserPool, corpus: CorpusServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "browser_relaunch_backoff_seconds", 0)
    scope = _scope()
    session = await real_pool.acquire_session(scope)
    await session.navigate(corpus.public_url("/catalogue"))
    dead = real_pool._browser
    assert dead is not None

    await dead.close()  # what a crash or the OOM killer leaves: a disconnected browser

    assert not real_pool.is_healthy
    again = await real_pool.acquire_session(scope)
    view = await again.navigate(corpus.public_url("/catalogue"))
    assert again is not session
    assert real_pool.is_healthy
    assert "Chaussures" in view.content


async def test_a_browser_nobody_uses_stops_and_comes_back(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope = _scope()
    await real_pool.acquire_session(scope)
    await real_pool.release_session(scope)

    await real_pool.stop_unused()

    assert real_pool._browser is None
    session = await real_pool.acquire_session(scope)
    view = await session.navigate(corpus.public_url("/catalogue"))
    assert "Chaussures" in view.content


async def test_a_crashed_tab_leaves_and_the_next_navigation_opens_another(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await real_pool.acquire_session(_scope())
    await session.navigate(corpus.public_url("/catalogue"))
    crashed = session.page
    assert crashed is not None
    cdp = await session.context.new_cdp_session(crashed)

    # Measured: the call never returns once the renderer is dead; the tab says it crashed.
    with suppress(TimeoutError):
        await asyncio.wait_for(cdp.send("Page.crash"), timeout=2)
    for _ in range(40):
        if session.page is not crashed:
            break
        await asyncio.sleep(0.05)

    assert session.page is not crashed
    view = await session.navigate(corpus.public_url("/catalogue"))
    assert "Chaussures" in view.content


async def test_a_worn_out_session_is_recycled_between_tasks_on_its_page(
    real_pool: BrowserPool, corpus: CorpusServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "browser_max_navigations_per_session", 1)
    scope = _scope()
    worn = await real_pool.acquire_session(scope)
    await worn.navigate(corpus.public_url("/catalogue"))
    recycled = _events("session_recycled")

    fresh = await real_pool.acquire_session(scope)

    assert fresh is not worn
    assert fresh.page is not None and fresh.page.url == corpus.public_url("/catalogue")
    assert _events("session_recycled") == recycled + 1
