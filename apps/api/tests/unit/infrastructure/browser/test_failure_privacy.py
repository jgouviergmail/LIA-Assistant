"""Redis/page/SSRF failures expose facts above DEBUG, never their private text."""

from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import structlog
from redis.exceptions import ConnectionError as RedisConnectionError

from src.domains.agents.tools import browser_page_tools, browser_tool_support
from src.infrastructure.browser import pool, security
from src.infrastructure.browser.models import BrowserSessionInfo
from src.infrastructure.browser.session import BrowserSession
from src.infrastructure.resilience import circuit_breaker
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import open_guard
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit
PRIVATE = "private mailbox body https://example.org/path?secret=yes"


@pytest.fixture(autouse=True)
def _independent_cdp_health(monkeypatch: pytest.MonkeyPatch) -> None:
    # Deliberate failures belong to this test, not the next test's service.
    breaker = circuit_breaker.CircuitBreaker("browser_cdp")
    monkeypatch.setattr(circuit_breaker, "get_circuit_breaker", lambda service: breaker)


@pytest.mark.parametrize("operation", ["reserve", "own", "recover", "update", "remove"])
@pytest.mark.parametrize("error_type", [OSError, RedisConnectionError])
async def test_a_redis_outage_keeps_its_fallback_and_no_private_log(
    operation: str, error_type: type[Exception]
) -> None:
    browser_pool = pool.BrowserPool()
    browser_pool._session_info[browser_scope("owner")] = BrowserSessionInfo(
        session_id="test-owner-token",
        user_id=str(browser_scope("owner").owner_id),
        runtime_id=browser_scope("owner").runtime_id,
        created_at=datetime.now(UTC),
        worker_pid=1,
    )
    with (
        contextmanager(fresh_module_logger)(pool),
        patch(
            "src.infrastructure.cache.redis.get_redis_cache",
            AsyncMock(side_effect=error_type(PRIVATE)),
        ),
        structlog.testing.capture_logs() as captured,
    ):
        if operation == "reserve":
            # No address to recover and no previous holder to ask: a new page, locally.
            assert await browser_pool._reserve_session_redis(browser_scope("owner")) == (
                None,
                None,
            )
        elif operation == "own":
            assert await browser_pool._owns_session(browser_scope("owner")) is True
        elif operation == "recover":
            assert await browser_pool._get_recovery_url(browser_scope("owner")) is None
        elif operation == "update":
            await browser_pool.update_session_redis(browser_scope("owner"), PRIVATE, PRIVATE)
        else:
            await browser_pool._remove_session_redis(browser_scope("owner"))
    visible = [entry for entry in captured if entry["log_level"] != "debug"]
    assert len(visible) == 1
    assert visible[0]["error_type"] == error_type.__name__
    assert PRIVATE not in str(visible)


async def test_a_guard_failure_still_aborts_without_logging_the_request() -> None:
    policy = security.BrowserSecurityPolicy()
    context = MagicMock(route=AsyncMock(), route_web_socket=AsyncMock())
    await policy.guard_context(context)
    handler = context.route.call_args.args[1]
    request = MagicMock(url="https://example.org/path?secret=yes", resource_type="xhr")
    route = MagicMock(abort=AsyncMock(), continue_=AsyncMock(), request=request)
    with (
        contextmanager(fresh_module_logger)(security),
        patch.object(policy, "destination_is_public", AsyncMock(side_effect=RuntimeError(PRIVATE))),
        structlog.testing.capture_logs() as captured,
    ):
        await handler(route)
    route.abort.assert_awaited_once_with("blockedbyclient")
    route.continue_.assert_not_awaited()
    visible = [entry for entry in captured if entry["log_level"] != "debug"]
    assert len(visible) == 1
    assert visible[0]["error_type"] == "RuntimeError"
    assert "secret=yes" not in str(visible)
    assert PRIVATE not in str(visible)


@pytest.mark.parametrize("fails", [False, True], ids=["empty-page", "failed-read"])
async def test_a_failed_snapshot_is_distinct_from_a_successful_empty_page(fails: bool) -> None:
    page = MagicMock(url="https://example.org", is_closed=MagicMock(return_value=False))
    page.title = AsyncMock(return_value="Empty page")
    page.aria_snapshot = AsyncMock(
        side_effect=RuntimeError(PRIVATE) if fails else None, return_value=""
    )
    session = BrowserSession(browser_scope("owner"), MagicMock(), MagicMock(), open_guard())
    session.page = page
    with (
        patch.object(
            browser_tool_support,
            "validate_runtime_config",
            return_value=SimpleNamespace(user_id="owner"),
        ),
        patch.object(
            browser_tool_support,
            "get_browser_session",
            AsyncMock(return_value=(MagicMock(), session)),
        ),
        patch.object(browser_tool_support, "emit_progressive_screenshot", AsyncMock()),
    ):
        result = await browser_page_tools.browser_snapshot_tool.coroutine()
    assert result.success is not fails
    if fails:
        assert result.error_code == "EXTERNAL_API_ERROR"
        assert PRIVATE not in result.message
    else:
        assert result.structured_data["interactive_count"] == 0
