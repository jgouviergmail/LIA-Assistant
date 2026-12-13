"""An awaited navigation is work, not an idle browser session."""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from structlog.testing import capture_logs

from src.core.config import settings
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import open_guard


@pytest.mark.parametrize("cancel", [False, True])
async def test_idle_cleanup_retains_an_inflight_navigation_and_closes_after_it_becomes_idle(
    monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    entered, finish = asyncio.Event(), asyncio.Event()

    async def goto(*args: object, **kwargs: object) -> None:
        entered.set()
        await finish.wait()

    page = MagicMock()
    page.is_closed.return_value = False
    page.url = "https://example.test/"
    page.goto = goto
    page.wait_for_load_state = AsyncMock()
    page.close = AsyncMock()
    context = MagicMock(close=AsyncMock())
    security = MagicMock(validate_navigation_url=AsyncMock(return_value=(True, "")))
    session = BrowserSession(browser_scope("user"), context, security, open_guard())
    session.page = page
    monkeypatch.setattr("src.infrastructure.browser.session.settle_consent", AsyncMock())
    monkeypatch.setattr(session, "_view", AsyncMock())
    pool = BrowserPool()
    pool._sessions[browser_scope("user")] = session
    monkeypatch.setattr(pool, "_owns_session", AsyncMock(return_value=True))
    monkeypatch.setattr(pool, "_remove_session_redis", AsyncMock())
    from src.infrastructure.browser.pool import browser_sessions_active

    browser_sessions_active.inc()
    navigation = asyncio.create_task(session.navigate("https://example.test"))
    await asyncio.wait_for(entered.wait(), 1)
    session.last_activity = time.monotonic() - settings.browser_session_timeout_seconds - 1
    with capture_logs() as logs:
        try:
            await pool.cleanup_expired()
            closed_while_busy = context.close.await_count
            said_while_busy = [log["event"] for log in logs]
        finally:
            if cancel:
                navigation.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await navigation
            else:
                finish.set()
                await navigation
            session.last_activity = time.monotonic() - settings.browser_session_timeout_seconds - 1
            await pool.cleanup_expired()

    assert closed_while_busy == 0, "idle cleanup closed a navigation still awaiting its page"
    assert "browser_session_retired" not in said_while_busy  # kept, and said nothing else
    context.close.assert_awaited_once()
    assert browser_scope("user") not in pool._sessions
    retired = [log for log in logs if log["event"] == "browser_session_retired"]
    assert len(retired) == 1
    assert retired[0]["quiet_seconds"] >= settings.browser_session_timeout_seconds
