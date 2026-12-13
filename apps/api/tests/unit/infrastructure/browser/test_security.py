"""
Unit tests for browser security policy and the per-context network guard.

The guard's routing on a real Chromium (redirect hops, popups, WebSockets, service
workers, downloads) is proven in ``test_network_guard_real_browser.py``; these tests
pin the decisions themselves, branch by branch, without a browser.

Phase: evolution F7 — Browser Control (Playwright)
"""

import time
from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, PropertyMock

import pytest
from playwright.async_api import Error as PlaywrightError
from structlog.testing import capture_logs

from src.core.constants import BROWSER_BLOCKED_SCHEMES
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.security import (
    _ALLOWED_KEYS,
    _MAX_FILL_VALUE_LENGTH,
    BrowserSecurityPolicy,
    ContextNetworkGuard,
    DestinationCheck,
    _HostVerdictCache,
    _relaunched,
    http_equivalent,
    is_download,
)
from src.infrastructure.utils.url_validation import UrlValidationResult
from tests.support.structlog_capture import fresh_module_logger


@pytest.fixture(autouse=True)
def _fresh_module_logger() -> Iterator[None]:
    """Keep `capture_logs` reliable under xdist — see `tests/support`."""
    from src.infrastructure.browser import security

    yield from fresh_module_logger(security)


@pytest.fixture
def enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enforcement on, whatever the environment says."""
    monkeypatch.setattr(
        "src.infrastructure.browser.security.settings.browser_ssrf_enforce", True, raising=False
    )


@pytest.fixture
def reporting(monkeypatch: pytest.MonkeyPatch) -> None:
    """Report-only (``BROWSER_SSRF_ENFORCE=false``), whatever the environment says."""
    monkeypatch.setattr(
        "src.infrastructure.browser.security.settings.browser_ssrf_enforce", False, raising=False
    )


def _force_verdict(monkeypatch: pytest.MonkeyPatch, *, valid: bool) -> list[str]:
    """Replace the SSRF validator with a recorder — no DNS in unit tests.

    Args:
        monkeypatch: pytest fixture.
        valid: Verdict the stub returns.

    Returns:
        The list of URLs the validator was actually asked about, which is how
        the cache tests count resolutions.
    """
    seen: list[str] = []

    async def _fake_validate_url(url: str) -> MagicMock:
        seen.append(url)
        return MagicMock(valid=valid, error=None if valid else "blocked")

    monkeypatch.setattr(
        "src.domains.agents.web_fetch.url_validator.validate_url",
        _fake_validate_url,
    )
    return seen


def _table(*public_hosts: str) -> DestinationCheck:
    """A destination check that calls public exactly the hosts given."""

    async def check(url: str) -> UrlValidationResult:
        from urllib.parse import urlparse

        if urlparse(url).hostname in public_hosts:
            return UrlValidationResult(valid=True, url=url, resolved_ips=("203.0.113.7",))
        return UrlValidationResult(valid=False, url=url, error="not public")

    return check


def _make_route(
    url: str,
    resource_type: str = "document",
    *,
    status: int = 200,
    headers: dict[str, str] | None = None,
    method: str = "GET",
) -> MagicMock:
    """Build a mock Playwright ``Route`` as the guard sees it.

    Args:
        url: URL carried by the intercepted request.
        resource_type: Playwright resource type ("document", "image", ...).
        status: Status of the answer ``route.fetch`` returns (documents only).
        headers: Headers of that answer, lower-cased like Playwright's.
        method: The request's method (a document POST asks the post net).

    Returns:
        MagicMock route with async ``abort``/``continue_``/``fetch``/``fulfill``; a
        document is a navigation of its page's MAIN frame.
    """
    route = MagicMock()
    route.request.url = url
    route.request.method = method
    route.request.resource_type = resource_type
    route.request.is_navigation_request = MagicMock(return_value=resource_type == "document")
    route.request.frame.parent_frame = None
    route.abort = AsyncMock()
    route.continue_ = AsyncMock()
    route.fulfill = AsyncMock()
    route.fetch = AsyncMock(return_value=MagicMock(status=status, headers=headers or {}))
    return route


def _websocket(url: str) -> MagicMock:
    """A mock ``WebSocketRoute``: ``close`` is async, ``connect_to_server`` is not."""
    websocket = MagicMock()
    websocket.url = url
    websocket.close = AsyncMock()
    websocket.connect_to_server = MagicMock()
    return websocket


async def _install(policy: BrowserSecurityPolicy) -> tuple[ContextNetworkGuard, MagicMock]:
    """Install the guard on a mock context; return it and that context."""
    context = MagicMock()
    context.route = AsyncMock()
    context.route_web_socket = AsyncMock()
    return await policy.guard_context(context), context


async def _run_guard(policy: BrowserSecurityPolicy, route: MagicMock) -> ContextNetworkGuard:
    """Feed one request to the handler the guard registered on the context."""
    guard, context = await _install(policy)
    await context.route.call_args.args[1](route)
    return guard


class TestBrowserSecurityPolicy:
    """Tests for BrowserSecurityPolicy."""

    def setup_method(self) -> None:
        """Create a fresh policy for each test."""
        self.policy = BrowserSecurityPolicy()

    @pytest.mark.asyncio
    async def test_validate_blocked_scheme_javascript(self) -> None:
        """Blocked scheme javascript: returns invalid."""
        is_valid, error = await self.policy.validate_navigation_url("javascript:alert(1)")
        assert not is_valid
        assert "Blocked URL scheme" in error

    @pytest.mark.asyncio
    async def test_validate_blocked_scheme_file(self) -> None:
        """Blocked scheme file: returns invalid."""
        is_valid, error = await self.policy.validate_navigation_url("file:///etc/passwd")
        assert not is_valid
        assert "Blocked URL scheme" in error

    @pytest.mark.asyncio
    async def test_validate_blocked_scheme_data(self) -> None:
        """Blocked scheme data: returns invalid."""
        is_valid, error = await self.policy.validate_navigation_url("data:text/html,<h1>Hi</h1>")
        assert not is_valid
        assert "Blocked URL scheme" in error

    @pytest.mark.asyncio
    async def test_validate_blocked_schemes_complete(self) -> None:
        """All schemes in BROWSER_BLOCKED_SCHEMES are blocked."""
        for scheme in BROWSER_BLOCKED_SCHEMES:
            is_valid, _ = await self.policy.validate_navigation_url(f"{scheme}://something")
            assert not is_valid, f"Scheme {scheme} should be blocked"

    @pytest.mark.asyncio
    async def test_the_injected_destination_check_decides_both_layers(self) -> None:
        """One table answers for the agent's URL and for every request alike."""
        policy = BrowserSecurityPolicy(destination_check=_table("shop.example"))

        assert await policy.validate_navigation_url("https://shop.example/a") == (True, "")
        assert (await policy.validate_navigation_url("http://10.0.0.5/"))[0] is False
        assert await policy.destination_is_public("https://shop.example/b") is True
        assert await policy.destination_is_public("http://10.0.0.5/") is False

    def test_validate_key_allowed(self) -> None:
        """Allowed keys return True."""
        for key in _ALLOWED_KEYS:
            assert self.policy.validate_key(key), f"Key {key} should be allowed"

    def test_validate_key_blocked(self) -> None:
        """Non-whitelisted keys return False."""
        assert not self.policy.validate_key("F12")
        assert not self.policy.validate_key("Meta")
        assert not self.policy.validate_key("Control+C")
        assert not self.policy.validate_key("")
        assert not self.policy.validate_key("a")

    def test_sanitize_normal_value(self) -> None:
        """Normal text passes through unchanged."""
        assert self.policy.sanitize_fill_value("Hello World") == "Hello World"

    def test_sanitize_strips_control_chars(self) -> None:
        """Control characters are stripped."""
        # \x00 (null), \x07 (bell), \x1f (unit separator)
        result = self.policy.sanitize_fill_value("Hello\x00World\x07Test\x1f")
        assert result == "HelloWorldTest"

    def test_sanitize_preserves_newlines_tabs(self) -> None:
        """Newlines and tabs are preserved (for textareas)."""
        result = self.policy.sanitize_fill_value("Line1\nLine2\tTabbed")
        assert "\n" in result
        assert "\t" in result

    def test_sanitize_enforces_max_length(self) -> None:
        """Values exceeding max length are truncated."""
        long_value = "A" * (_MAX_FILL_VALUE_LENGTH + 1000)
        result = self.policy.sanitize_fill_value(long_value)
        assert len(result) == _MAX_FILL_VALUE_LENGTH

    def test_sanitize_empty_value(self) -> None:
        """Empty value returns empty."""
        assert self.policy.sanitize_fill_value("") == ""


class TestBlockedDomains:
    """Tests for custom domain blocking via settings."""

    def test_blocked_domains_parsed(self) -> None:
        """Blocked domains from settings are parsed correctly."""
        policy = BrowserSecurityPolicy()
        # Default is empty — no custom domains blocked
        assert isinstance(policy._blocked_domains, set)


class TestPureRules:
    """The two rules the guard applies to what it reads."""

    @pytest.mark.parametrize(
        ("url", "judged"),
        [
            ("ws://10.0.0.5:6379/x", "http://10.0.0.5:6379/x"),
            ("wss://chat.example/live", "https://chat.example/live"),
            ("https://shop.example/a", "https://shop.example/a"),
        ],
    )
    def test_a_websocket_is_judged_as_its_http_twin(self, url: str, judged: str) -> None:
        """The validator speaks HTTP: a WebSocket's host must not escape it by scheme."""
        assert http_equivalent(url) == judged

    @pytest.mark.parametrize(
        ("headers", "download"),
        [
            ({"content-disposition": "attachment; filename=f.html"}, True),
            ({"content-disposition": "Attachment", "content-type": "text/html"}, True),
            ({}, False),
            ({"content-disposition": "inline", "content-type": "text/html; charset=utf-8"}, False),
            ({"content-type": "text/csv"}, True),
            ({"content-type": "image/png"}, False),
            ({"content-type": "application/pdf"}, True),
            ({"content-type": "application/json"}, False),
            ({"content-type": "application/zip"}, True),
            ({"content-type": "font/woff2"}, True),
        ],
        ids=[
            "attachment",
            "attachment-whatever-its-type",
            "no-type-is-sniffed",
            "shown-family",
            "saved-within-a-shown-family",
            "shown-media",
            "viewer-the-agent-cannot-read",
            "shown-application-type",
            "any-other-application-type",
            "other-family",
        ],
    )
    def test_a_download_is_recognised_by_its_answer_never_its_address(
        self, headers: dict[str, str], download: bool
    ) -> None:
        """A page called /downloads is a page; an attachment is a download."""
        assert is_download(headers) is download


class TestContextNetworkGuard:
    """The guard on everything a context's pages do (SEC-032).

    ``validate_navigation_url`` covers only the URL the agent explicitly asks
    for. Redirects, sub-resources, frames, workers, XHR, popups and click-driven
    navigations reach the guard instead; it used to sit on one page, see only the
    first URL of a redirect and forward everything else.
    """

    @pytest.mark.asyncio
    async def test_it_is_installed_on_the_context_for_requests_and_websockets(self) -> None:
        """On the context, so a popup's first request is judged too."""
        guard, context = await _install(BrowserSecurityPolicy())

        assert context.route.await_args.args[0] == "**/*"
        assert context.route.await_args.args[1] == guard.on_request
        assert context.route_web_socket.await_args.args[1] == guard.on_websocket

    @pytest.mark.asyncio
    async def test_blocked_scheme_is_aborted(self) -> None:
        """A blocked scheme is aborted, not forwarded."""
        route = _make_route("javascript:alert(1)", resource_type="script")
        await _run_guard(BrowserSecurityPolicy(), route)
        route.abort.assert_awaited_once_with("blockedbyclient")
        route.continue_.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_public_sub_resource_is_forwarded(self, enforced: None) -> None:
        """A browser that blocks every sub-resource renders nothing."""
        route = _make_route("https://shop.example/app.js", resource_type="script")

        await _run_guard(BrowserSecurityPolicy(destination_check=_table("shop.example")), route)

        route.continue_.assert_awaited_once()
        route.abort.assert_not_awaited()
        route.fetch.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_public_document_is_fetched_without_following_redirects(
        self, enforced: None
    ) -> None:
        """Playwright shows a route only the first URL: the guard fetches hop by hop."""
        route = _make_route("https://shop.example/article", headers={"content-type": "text/html"})

        await _run_guard(BrowserSecurityPolicy(destination_check=_table("shop.example")), route)

        assert route.fetch.await_args.kwargs["max_redirects"] == 0
        route.fulfill.assert_awaited_once_with(response=route.fetch.return_value)
        route.abort.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_redirect_to_a_non_public_hop_is_refused_before_it_is_followed(
        self, enforced: None
    ) -> None:
        """The hop is judged before the browser could request it."""
        route = _make_route(
            "https://shop.example/go", status=302, headers={"location": "http://10.0.0.5/admin"}
        )

        guard = await _run_guard(
            BrowserSecurityPolicy(destination_check=_table("shop.example")), route
        )

        route.abort.assert_awaited_once_with("blockedbyclient")
        route.fulfill.assert_not_awaited()
        assert guard.take_refusal(route.request.frame.page) is BrowserRefusalReason.BLOCKED_URL

    @pytest.mark.asyncio
    async def test_a_relative_redirect_is_judged_against_the_request_address(
        self, enforced: None
    ) -> None:
        """``Location: /next`` stays on the public host and is followed."""
        route = _make_route("https://shop.example/go", status=301, headers={"location": "/next"})

        await _run_guard(BrowserSecurityPolicy(destination_check=_table("shop.example")), route)

        route.fulfill.assert_awaited_once()
        route.abort.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_an_attachment_is_refused_as_a_download(self, enforced: None) -> None:
        """Nothing the agent can read comes of a download; nothing lands on the disk."""
        route = _make_route(
            "https://shop.example/invoice", headers={"content-disposition": "attachment"}
        )

        guard = await _run_guard(
            BrowserSecurityPolicy(destination_check=_table("shop.example")), route
        )

        route.abort.assert_awaited_once_with("blockedbyclient")
        assert guard.take_refusal(route.request.frame.page) is BrowserRefusalReason.DOWNLOAD_REFUSED

    @pytest.mark.asyncio
    async def test_a_site_that_fails_is_a_network_failure_not_a_refusal(
        self, enforced: None
    ) -> None:
        """An unreachable site must not read as « blocked by the security policy »."""
        route = _make_route("https://shop.example/down")
        route.fetch = AsyncMock(side_effect=ConnectionResetError("reset"))

        guard = await _run_guard(
            BrowserSecurityPolicy(destination_check=_table("shop.example")), route
        )

        route.abort.assert_awaited_once_with("failed")
        assert guard.take_refusal(route.request.frame.page) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("url", "resource_type"),
        [
            ("http://127.0.0.1:8000/internal", "xhr"),
            ("http://169.254.169.254/latest/meta-data/", "fetch"),
            ("http://10.0.0.5/admin", "document"),
            ("http://[::1]:8000/internal", "script"),
        ],
        ids=["loopback", "cloud-metadata", "private", "ipv6-loopback"],
    )
    async def test_non_public_destination_is_aborted(
        self, enforced: None, url: str, resource_type: str
    ) -> None:
        """A request on an internal address is refused before anything is sent."""
        route = _make_route(url, resource_type=resource_type)

        await _run_guard(BrowserSecurityPolicy(), route)

        route.abort.assert_awaited_once_with("blockedbyclient")
        route.continue_.assert_not_awaited()
        route.fetch.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_guard_failure_fails_closed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A failure inside the guard aborts: a forwarded request could reach an internal service."""
        _force_verdict(monkeypatch, valid=True)
        route = _make_route("https://example.com/asset.js", resource_type="script")
        type(route.request).resource_type = PropertyMock(side_effect=RuntimeError("boom"))

        await _run_guard(BrowserSecurityPolicy(), route)

        route.abort.assert_awaited_once_with("blockedbyclient")
        route.continue_.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_refusal_is_said_once(self, enforced: None) -> None:
        """The session reads a refusal once; the next action starts clean."""
        route = _make_route("http://10.0.0.5/admin")
        guard = await _run_guard(BrowserSecurityPolicy(), route)
        page = route.request.frame.page

        assert guard.take_refusal(page) is BrowserRefusalReason.BLOCKED_URL
        assert guard.take_refusal(page) is None

    @pytest.mark.asyncio
    async def test_a_non_public_final_location_is_refused(self) -> None:
        """Whatever led there, an internal address is never read."""
        guard, _ = await _install(BrowserSecurityPolicy(destination_check=_table("shop.example")))

        await guard.ensure_public("https://shop.example/ok")
        await guard.ensure_public("about:blank")
        with pytest.raises(BrowserRefusal) as refused:
            await guard.ensure_public("http://10.0.0.5/")
        assert refused.value.reason is BrowserRefusalReason.BLOCKED_URL

    @pytest.mark.asyncio
    async def test_a_refused_frame_is_not_a_refusal_of_its_page(self, enforced: None) -> None:
        """An internal iframe is refused; the page that embeds it stays readable."""
        route = _make_route("http://10.0.0.5/widget")
        route.request.frame.parent_frame = MagicMock()

        guard = await _run_guard(BrowserSecurityPolicy(), route)

        route.abort.assert_awaited_once_with("blockedbyclient")
        assert guard.take_refusal(route.request.frame.page) is None

    @pytest.mark.asyncio
    async def test_a_document_with_no_frame_yet_is_refused_as_a_block(self, enforced: None) -> None:
        """A popup's first request has no frame (Playwright raises): a refusal kept for its tab."""
        route = _make_route("http://10.0.0.5/popup")
        type(route.request).frame = PropertyMock(side_effect=PlaywrightError("no frame yet"))

        with capture_logs() as logs:
            guard = await _run_guard(BrowserSecurityPolicy(), route)

        route.abort.assert_awaited_once_with("blockedbyclient")
        events = [entry["event"] for entry in logs]
        assert "browser_request_blocked" in events
        assert "browser_request_guard_failed" not in events
        assert guard.take_unborn_refusal() is BrowserRefusalReason.BLOCKED_URL
        assert guard.take_unborn_refusal() is None

    @pytest.mark.asyncio
    async def test_a_page_closed_while_its_document_loads_is_no_guard_failure(
        self, enforced: None
    ) -> None:
        """Closing a session mid-load answers nothing, raises nothing, counts no failure."""
        route = _make_route("https://shop.example/article")
        route.fetch = AsyncMock(side_effect=PlaywrightError("target closed"))
        route.abort = AsyncMock(side_effect=PlaywrightError("target closed"))

        with capture_logs() as logs:
            await _run_guard(BrowserSecurityPolicy(destination_check=_table("shop.example")), route)

        assert "browser_request_guard_failed" not in [entry["event"] for entry in logs]

    @pytest.mark.asyncio
    async def test_a_document_its_page_stopped_waiting_for_is_aborted(self, enforced: None) -> None:
        """A fetched document that can no longer be delivered fails; it never stalls."""
        route = _make_route("https://shop.example/article", headers={"content-type": "text/html"})
        route.fulfill = AsyncMock(side_effect=PlaywrightError("target closed"))

        await _run_guard(BrowserSecurityPolicy(destination_check=_table("shop.example")), route)

        route.abort.assert_awaited_once_with("failed")


class TestWebSocketGuard:
    """A WebSocket is judged before its handshake leaves."""

    @pytest.mark.asyncio
    async def test_an_internal_websocket_is_closed(self, enforced: None) -> None:
        guard, _ = await _install(BrowserSecurityPolicy(destination_check=_table("chat.example")))
        websocket = _websocket("ws://10.0.0.5:6379/x")

        await guard.on_websocket(websocket)

        websocket.close.assert_awaited_once()
        websocket.connect_to_server.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_public_websocket_reaches_its_server(self, enforced: None) -> None:
        guard, _ = await _install(BrowserSecurityPolicy(destination_check=_table("chat.example")))
        websocket = _websocket("wss://chat.example/live")

        await guard.on_websocket(websocket)

        websocket.connect_to_server.assert_called_once()
        websocket.close.assert_not_awaited()


class TestReportOnlyMode:
    """``BROWSER_SSRF_ENFORCE=false`` observes before it blocks."""

    @pytest.mark.asyncio
    async def test_report_only_forwards_but_logs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """With enforcement off, a would-be block is logged and forwarded.

        Real pages pull CDNs, fonts and analytics; the block rate can be
        measured on live traffic before enforcing. The log line is the measurement.
        """
        monkeypatch.setattr(
            "src.infrastructure.browser.security.settings.browser_ssrf_enforce",
            False,
            raising=False,
        )
        route = _make_route("http://127.0.0.1:8000/internal", resource_type="xhr")

        with capture_logs() as logs:
            await _run_guard(BrowserSecurityPolicy(), route)

        route.continue_.assert_awaited_once()
        route.abort.assert_not_awaited()
        assert any(entry["event"] == "browser_request_ssrf_report_only" for entry in logs)

    @pytest.mark.asyncio
    async def test_a_redirect_to_a_blocked_scheme_is_refused_all_the_same(
        self, reporting: None
    ) -> None:
        """A blocked scheme is refused in every mode, whichever hop names it."""
        route = _make_route(
            "https://shop.example/go", status=302, headers={"location": "file:///etc/passwd"}
        )

        await _run_guard(BrowserSecurityPolicy(destination_check=_table("shop.example")), route)

        route.abort.assert_awaited_once_with("blockedbyclient")
        route.fulfill.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_websocket_the_guard_cannot_judge_is_closed_all_the_same(
        self, reporting: None
    ) -> None:
        """Report-only relaxes a verdict, never a failure to reach one."""

        async def resolver_down(url: str) -> UrlValidationResult:
            raise RuntimeError("resolver down")

        guard, _ = await _install(BrowserSecurityPolicy(destination_check=resolver_down))
        websocket = _websocket("wss://chat.example/live")

        await guard.on_websocket(websocket)

        websocket.close.assert_awaited_once()
        websocket.connect_to_server.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_page_on_a_non_public_address_is_read_and_logged(self, reporting: None) -> None:
        """The page check follows the mode the requests follow."""
        guard, _ = await _install(BrowserSecurityPolicy(destination_check=_table()))

        with capture_logs() as logs:
            await guard.ensure_public("http://10.0.0.5/")

        assert any(entry["event"] == "browser_page_ssrf_report_only" for entry in logs)


class TestHostVerdictCache:
    """One DNS resolution per host, not per request."""

    @pytest.mark.asyncio
    async def test_repeated_hosts_resolve_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A page pulling many sub-resources must not pay a lookup each time.

        Without this the guard adds a DNS round-trip per request — hundreds on
        a content-heavy page — which is the kind of cost that gets a security
        control switched off.
        """
        calls = _force_verdict(monkeypatch, valid=True)
        policy = BrowserSecurityPolicy()

        for path in ("/a.js", "/b.css", "/c.png", "/d.woff"):
            await _run_guard(policy, _make_route(f"https://cdn.example.com{path}", "script"))

        assert len(calls) == 1, f"expected one resolution, got {len(calls)}"

    @pytest.mark.asyncio
    async def test_distinct_hosts_are_resolved_separately(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Caching is per host — a new host is always checked."""
        calls = _force_verdict(monkeypatch, valid=True)
        policy = BrowserSecurityPolicy()

        await _run_guard(policy, _make_route("https://a.example.com/x", "script"))
        await _run_guard(policy, _make_route("https://b.example.com/x", "script"))

        assert len(calls) == 2

    @pytest.mark.asyncio
    async def test_expired_entry_is_revalidated(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A verdict is not reused after its TTL."""
        calls = _force_verdict(monkeypatch, valid=True)
        monkeypatch.setattr(
            "src.infrastructure.browser.security.settings.browser_ssrf_cache_ttl_seconds",
            1,
            raising=False,
        )
        policy = BrowserSecurityPolicy()

        await _run_guard(policy, _make_route("https://cdn.example.com/a.js", "script"))
        # Advance past the TTL without sleeping. The real clock is captured
        # first: `security.time` IS the `time` module, so patching its attribute
        # in terms of itself would recurse.
        real_monotonic = time.monotonic
        monkeypatch.setattr(
            "src.infrastructure.browser.security.time.monotonic",
            lambda: real_monotonic() + 3600,
        )
        await _run_guard(policy, _make_route("https://cdn.example.com/b.js", "script"))

        assert len(calls) == 2

    def test_cache_evicts_least_recently_used(self) -> None:
        """Memory stays bounded whatever a page throws at it."""
        cache = _HostVerdictCache(ttl_seconds=60, max_hosts=2)

        cache.set("a.example", True)
        cache.set("b.example", True)
        cache.get("a.example")  # a becomes the most recent
        cache.set("c.example", True)

        assert cache.get("b.example") is None, "the least recently used host should be evicted"
        assert cache.get("a.example") is True
        assert cache.get("c.example") is True


def _redirect(status: int, **headers: str) -> MagicMock:
    """A fetched redirect, as ``route.fetch`` hands it (status and lower-cased headers)."""
    return MagicMock(status=status, headers=headers)


class TestRelaunchedRedirect:
    """A judged redirect is handed back as a new navigation, so its next hop is routed too."""

    def test_a_redirect_of_a_get_becomes_a_document_replacing_itself(self) -> None:
        relaunch = _relaunched("GET", _redirect(302), "https://example.org/next?a=1")

        assert relaunch is not None
        assert relaunch.headers["cache-control"] == "no-store"
        assert 'location.replace("https://example.org/next?a=1")' in relaunch.body

    @pytest.mark.parametrize("status", [301, 302, 303])
    def test_a_post_answered_by_get_redirect_is_relaunched_by_get(self, status: int) -> None:
        assert _relaunched("POST", _redirect(status), "https://example.org/done") is not None

    @pytest.mark.parametrize("status", [307, 308])
    def test_a_redirect_keeping_a_post_is_handed_back_as_it_came(self, status: int) -> None:
        assert _relaunched("POST", _redirect(status), "https://example.org/again") is None
        assert _relaunched("GET", _redirect(status), "https://example.org/again") is not None

    def test_a_hop_out_of_the_web_is_handed_back_as_it_came(self) -> None:
        assert _relaunched("GET", _redirect(302), "myapp://callback?code=1") is None

    def test_the_cookies_the_redirect_sets_ride_along(self) -> None:
        relaunch = _relaunched(
            "GET", _redirect(302, **{"set-cookie": "a=1; Path=/\nb=2; Path=/"}), "https://x.org/"
        )

        assert relaunch is not None
        assert relaunch.headers["set-cookie"] == "a=1; Path=/\nb=2; Path=/"

    def test_no_markup_leaves_the_address(self) -> None:
        relaunch = _relaunched(
            "GET", _redirect(302), "https://x.org/?q=</script><script>alert(1)</script>"
        )

        assert relaunch is not None
        assert relaunch.body.count("</script>") == 1  # the document's own closing tag only
        assert "u003c/script>" in relaunch.body  # the address kept, its markup escaped
