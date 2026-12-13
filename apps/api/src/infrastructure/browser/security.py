"""
Browser security policy: what the browser may reach, type and press.

Two layers judge a destination. :meth:`BrowserSecurityPolicy.validate_navigation_url`
answers for the URL the agent asks to open. Everything the page does next —
sub-resources, frames, workers, XHR, form posts, popups, WebSockets and every hop of
a document's redirects — reaches the :class:`ContextNetworkGuard` installed on the
browser CONTEXT, so a popup is judged from its first request (``page.route`` never
sees it).

Playwright hands a route the FIRST URL of a redirect only, on the page as on the
context (measured on Chromium 156, 2026-12-06), and a fulfilled redirect is followed
without routing its next hop (2026-12-07). A document is therefore fetched without
following its redirect (``route.fetch(max_redirects=0)``), the ``Location`` judged,
and the redirect handed back as a document that replaces itself with its next hop: a
NEW navigation, routed and judged in turn — every hop (ADR-059 amendment (j)). A
307/308 of a POST is fulfilled as it came, its next hop judged once. A
sub-resource's redirect hops stay invisible to Playwright: such a request is blind —
the agent never reads its answer — and the deployment's egress filtering closes it
(ADR-059). Name resolution is repeated by the browser after the check, so DNS
rebinding is out of this layer's reach for the same reason.

Phase: evolution F7 — Browser Control (Playwright)
"""

from __future__ import annotations

import json
import re
import time
import weakref
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING
from urllib.parse import urldefrag, urljoin, urlparse

import structlog

from src.core.config import settings
from src.core.constants import BROWSER_BLOCKED_SCHEMES
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.post_net import PostNet
from src.infrastructure.browser.stakes import reads_by_contract
from src.infrastructure.observability.log_facts import url_host
from src.infrastructure.observability.metrics_browser import browser_requests_blocked_total

if TYPE_CHECKING:
    from playwright.async_api import (
        APIResponse,
        BrowserContext,
        Frame,
        Page,
        Request,
        Route,
        WebSocketRoute,
    )

    from src.infrastructure.utils.url_validation import UrlValidationResult

logger = structlog.get_logger(__name__)

#: Judges one URL: is it a public destination the browser may contact?
type DestinationCheck = Callable[[str], Awaitable[UrlValidationResult]]

#: The schemes a WebSocket URL is judged under: its HTTP twin names the same host.
_WEBSOCKET_SCHEMES = {"ws": "http", "wss": "https"}

#: A redirect answer whose next hop the guard judges before the browser follows it.
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
#: The redirects a browser follows by GET whatever the method that asked (301 and 302 by
#: long practice, 303 by definition); 307 and 308 keep it, so only a GET's are relaunched.
_FOLLOWED_BY_GET = frozenset({301, 302, 303})
#: The schemes a hop is relaunched to: an address of the web, never a script or a file.
_RELAUNCHED_SCHEMES = frozenset({"http", "https"})

#: What headless Chromium SHOWS as a document, measured type by type on 156
#: (2026-12-06; ``test_the_file_rule_agrees_with_the_engine`` re-measures it): these
#: families, any JSON syntax (the RFC 6839 ``+json`` suffix), these types, and
#: nothing else — every other type is saved (``+xml`` is NOT generic: SOAP and
#: MathML are saved while XHTML and the feeds are shown).
_SHOWN_FAMILIES = ("text/", "image/", "video/", "audio/")
_SHOWN_SUFFIXES = ("+json",)
_SHOWN_TYPES = frozenset(
    {
        "application/json",
        "application/xml",
        "application/xhtml+xml",
        "application/rss+xml",
        "application/atom+xml",
        "application/javascript",
        "application/x-javascript",
        "application/ecmascript",
        "application/vnd.apple.mpegurl",
        "multipart/x-mixed-replace",
    }
)
#: Within the shown families, the types Chromium saves all the same.
_SAVED_TYPES = frozenset(
    {
        "text/csv",
        "text/x-csv",
        "text/comma-separated-values",
        "text/tab-separated-values",
        "text/calendar",
        "text/x-vcalendar",
        "text/vcard",
        "text/x-vcard",
        "text/directory",
        "text/ldif",
        "text/qif",
        "text/x-qif",
        "text/vcalendar",
        "text/x-calendar",
        "text/tsv",
        "text/ofx",
        "text/x-vcf",
        "text/x-ms-iqy",
        "text/x-ms-odc",
        "text/x-ms-rqy",
        "text/x-ms-contact",
        "text/vnd.sun.j2me.app-descriptor",
        "text/rtf",
        "image/tiff",
    }
)
#: Shown in a viewer whose text no snapshot can read: a file to the agent.
_VIEWER_TYPES = frozenset({"application/pdf"})


def is_download(headers: dict[str, str]) -> bool:
    """Whether a document answer is a file rather than a page the agent can read.

    Args:
        headers: The answer's headers, names lower-cased (Playwright's form).

    Returns:
        True for an attachment, a type the browser saves, or a type it shows in a
        viewer the agent cannot read. An answer with no type is sniffed by the
        browser, never a file.
    """
    disposition = headers.get("content-disposition", "").strip().lower()
    if disposition.startswith("attachment"):
        return True
    content_type = headers.get("content-type", "").split(";")[0].strip().lower()
    if not content_type:
        return False
    if content_type in _SAVED_TYPES or content_type in _VIEWER_TYPES:
        return True
    return not (
        content_type.startswith(_SHOWN_FAMILIES)
        or content_type.endswith(_SHOWN_SUFFIXES)
        or content_type in _SHOWN_TYPES
    )


class GuardBlock(StrEnum):
    """Why the network guard refused a request (the metric's bounded label)."""

    SCHEME = "scheme"
    DESTINATION = "destination"
    REDIRECT = "redirect"
    WEBSOCKET = "websocket"
    DOWNLOAD = "download"
    GUARD_ERROR = "guard_error"
    FORM_POST = "form_post"  # a document POST no permit named (ADR-059 (g))


class _HostVerdictCache:
    """Bounded, expiring cache of per-host SSRF verdicts (SEC-032).

    The guard runs on EVERY request a page makes — a content-heavy page easily
    issues a few hundred — and the underlying check resolves DNS. Without a cache
    the guard would add a lookup per sub-resource and make browsing unusably slow,
    which is the kind of cost that gets a security control turned off.

    Entries expire quickly: a verdict is not reused for long after the name it
    judged could have changed address.
    """

    def __init__(self, *, ttl_seconds: int, max_hosts: int) -> None:
        self._ttl = ttl_seconds
        self._max = max_hosts
        self._entries: OrderedDict[str, tuple[float, bool]] = OrderedDict()

    def get(self, host: str) -> bool | None:
        """Return a cached verdict, or None when absent or expired."""
        entry = self._entries.get(host)
        if entry is None:
            return None
        expires_at, allowed = entry
        if time.monotonic() >= expires_at:
            del self._entries[host]
            return None
        self._entries.move_to_end(host)
        return allowed

    def set(self, host: str, allowed: bool) -> None:
        """Record a verdict, evicting the least recently used host when full."""
        self._entries[host] = (time.monotonic() + self._ttl, allowed)
        self._entries.move_to_end(host)
        while len(self._entries) > self._max:
            self._entries.popitem(last=False)


# Maximum length for fill values (prevents abuse)
_MAX_FILL_VALUE_LENGTH = 10_000

# Control characters to strip from fill values (except newline/tab)
_CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Allowed keyboard keys whitelist
_ALLOWED_KEYS = frozenset(
    {
        "Enter",
        "Tab",
        "Escape",
        "ArrowUp",
        "ArrowDown",
        "ArrowLeft",
        "ArrowRight",
        "Backspace",
        "Delete",
        "Space",
        "Home",
        "End",
        "PageUp",
        "PageDown",
    }
)


def http_equivalent(url: str) -> str:
    """The URL a destination check judges: a WebSocket URL as its HTTP twin.

    Args:
        url: A request or WebSocket URL.

    Returns:
        The same URL, with ``ws``/``wss`` mapped to ``http``/``https``.
    """
    parsed = urlparse(url)
    scheme = _WEBSOCKET_SCHEMES.get(parsed.scheme.lower())
    return parsed._replace(scheme=scheme).geturl() if scheme else url


async def _default_destination_check(url: str) -> UrlValidationResult:
    # Lazy import: the web_fetch facade imports agent modules at load time.
    from src.domains.agents.web_fetch.url_validator import validate_url

    return await validate_url(url)


class BrowserSecurityPolicy:
    """Security policy for browser automation.

    Provides URL validation, input sanitization, key validation and the
    per-context network guard that keeps the browser on public destinations.

    Args:
        destination_check: Judges whether a URL is a public destination. Defaults
            to the shared SSRF validator (DNS resolution + private-range refusal);
            a test hands its own table.
    """

    def __init__(self, destination_check: DestinationCheck | None = None) -> None:
        self._destination_check = destination_check or _default_destination_check
        self._blocked_domains: set[str] = set()
        if settings.browser_blocked_domains:
            self._blocked_domains = {
                d.strip().lower() for d in settings.browser_blocked_domains.split(",") if d.strip()
            }
        self._host_verdicts = _HostVerdictCache(
            ttl_seconds=settings.browser_ssrf_cache_ttl_seconds,
            max_hosts=settings.browser_ssrf_cache_max_hosts,
        )

    async def destination_is_public(self, url: str) -> bool:
        """Whether a URL's host is a public destination (SEC-032), cached per host.

        Args:
            url: URL about to be requested (a WebSocket URL is judged as its HTTP twin).

        Returns:
            True when the host may be contacted.
        """
        judged = http_equivalent(url)
        host = (urlparse(judged).hostname or "").lower()
        if not host:
            return False
        cached = self._host_verdicts.get(host)
        if cached is not None:
            return cached
        allowed = (await self._destination_check(judged)).valid
        self._host_verdicts.set(host, allowed)
        return allowed

    async def validate_navigation_url(self, url: str) -> tuple[bool, str]:
        """Validate a URL the agent asks to open.

        Args:
            url: The URL to validate.

        Returns:
            Tuple of (is_valid, error_message). error_message is empty if valid.
        """
        try:
            parsed = urlparse(url)
        except ValueError:
            return False, "Invalid URL format"
        if parsed.scheme.lower() in BROWSER_BLOCKED_SCHEMES:
            return False, f"Blocked URL scheme: {parsed.scheme}"
        if parsed.hostname and parsed.hostname.lower() in self._blocked_domains:
            return False, f"Blocked domain: {parsed.hostname}"
        result = await self._destination_check(url)
        if not result.valid:
            return False, result.error or "URL validation failed"
        return True, ""

    async def guard_context(
        self, context: BrowserContext, *, adopted: bool = False
    ) -> ContextNetworkGuard:
        """Install the network guard on every page, popup and worker of a context.

        Args:
            context: A freshly created context, before any page opens; or one another
                worker held (ADR-059 amendment (i)), whose WebSocket routing stays with
                that worker's connection until it ends (``route_websockets``).
            adopted: Whether the context was taken over from another worker.

        Returns:
            The guard, which the session asks whether a navigation was refused.
        """
        guard = ContextNetworkGuard(self, enforce=settings.browser_ssrf_enforce)
        await context.route("**/*", guard.on_request)
        if adopted:
            await guard.route_websockets(context)
        else:
            await context.route_web_socket(lambda _url: True, guard.on_websocket)
            guard.websockets_routed = True
        return guard

    @staticmethod
    def validate_key(key: str) -> bool:
        """Validate that a keyboard key is in the allowed whitelist.

        Args:
            key: The key name to validate (e.g., 'Enter', 'Tab').

        Returns:
            True if the key is allowed, False otherwise.
        """
        return key in _ALLOWED_KEYS

    def sanitize_fill_value(self, value: str) -> str:
        """Sanitize a value for form field filling.

        Strips control characters and enforces maximum length to prevent
        injection attacks via fill operations.

        Args:
            value: The raw value to sanitize.

        Returns:
            Sanitized value safe for form filling.
        """
        if len(value) > _MAX_FILL_VALUE_LENGTH:
            value = value[:_MAX_FILL_VALUE_LENGTH]
        return _CONTROL_CHARS_PATTERN.sub("", value)


class ContextNetworkGuard:
    """The network guard of ONE browser context.

    Every request of every page of the context reaches :meth:`on_request`, every
    WebSocket :meth:`on_websocket`. A refused document is remembered for the page
    that asked, so the session can say « blocked » instead of reading the error
    page Chromium draws in its place.

    ``BROWSER_SSRF_ENFORCE=false`` is report-only: the decision is logged and the
    request proceeds. A failure of the guard itself always refuses (fail closed).
    """

    def __init__(self, policy: BrowserSecurityPolicy, *, enforce: bool) -> None:
        self._policy = policy
        self._enforce = enforce
        self._refusals: weakref.WeakKeyDictionary[Page, BrowserRefusalReason] = (
            weakref.WeakKeyDictionary()
        )
        self._unborn_refusal: BrowserRefusalReason | None = None
        #: Every request that is no read asks it: what carries something of the person waits.
        self.posts = PostNet()
        #: Whether this worker routes the context's WebSockets. Playwright 1.63 gives that
        #: routing to ONE connection, kept until it ends (measured 2026-12-06): an adopted
        #: context's stay with the worker that first routed them, whose guard judges them
        #: by the same policy, until this one can take them up.
        self.websockets_routed = False
        #: The frame the running act works in: its documents answer to the act.
        self._act_frame: Frame | None = None
        #: Where the act began (its page, its frame): what those documents send is the act's.
        self._act_addresses: frozenset[str] = frozenset()

    async def route_websockets(self, context: BrowserContext) -> bool:
        """Take up the context's WebSocket routing; False while another connection holds it.

        Args:
            context: The context this guard routes.

        Returns:
            Whether this worker routes its WebSockets now (asked again at every
            acquisition and maintenance until it does).
        """
        if self.websockets_routed:
            return True
        from playwright.async_api import Error as PlaywrightError

        try:
            await context.route_web_socket(lambda _url: True, self.on_websocket)
        except PlaywrightError as exc:
            logger.debug("browser_websockets_routed_elsewhere", error_type=type(exc).__name__)
            return False
        self.websockets_routed = True
        return True

    def begin_act(self, frame: Frame | None, page_url: str, *, confirmed: bool = False) -> None:
        """The act about to run works in ``frame`` (None: unknown, the page's own counts).

        From now until it is over, what the documents it began on send by script answers to
        it: the page's, and its frame's (a widget another site serves sends from ITS frame).

        Args:
            frame: The frame of the element it acts on.
            page_url: The page's address.
            confirmed: Whether it is the act the person confirmed: what it sends is theirs.
        """
        self._act_frame = frame
        began_on = (page_url, *((frame.url,) if frame is not None else ()))
        self._act_addresses = frozenset(urldefrag(address)[0] for address in began_on)
        self.posts.begin_act(confirmed=confirmed)

    def act_over(self) -> None:
        """The act is over: its permit ends, no frame and no document answers to it."""
        self.posts.revoke()
        self._act_frame = None
        self._act_addresses = frozenset()

    def take_refusal(self, page: Page) -> BrowserRefusalReason | None:
        """Why a document of ``page`` was refused since the last call (then forgotten)."""
        return self._refusals.pop(page, None)

    def take_unborn_refusal(self) -> BrowserRefusalReason | None:
        """Why the first document of a tab not yet born was refused (then forgotten).

        A popup's first request comes before Playwright gives it a frame or a page, so its
        refusal belongs to no page yet: the session reads it when it adopts the new tab.
        """
        refused, self._unborn_refusal = self._unborn_refusal, None
        return refused

    async def ensure_public(self, url: str) -> None:
        """Refuse to read a page whose address is not a public destination.

        Args:
            url: The page's current address; non-HTTP addresses (``about:blank``,
                Chromium's error page) carry no remote content and pass.

        Raises:
            BrowserRefusal: ``BLOCKED_URL`` for an HTTP(S) address that is not
                public, unless the guard only reports.
        """
        if urlparse(url).scheme.lower() not in ("http", "https"):
            return
        if await self._policy.destination_is_public(url):
            return
        if not self._enforce:
            logger.warning("browser_page_ssrf_report_only", url_host=url_host(url))
            return
        raise BrowserRefusal(BrowserRefusalReason.BLOCKED_URL)

    async def on_request(self, route: Route) -> None:
        """Judge one request; fetch a document hop by hop so redirects are judged too."""
        request = route.request
        url = request.url
        try:
            block = await self._judge(url)
            if block is not None and self._refuse(route, block, url):
                await _abort(route, "blockedbyclient")
                return
            if not reads_by_contract(request.method) and self._held_back(request, url):
                # Held for the act that sent it; ``aborted`` keeps the page where it stood.
                await _abort(route, "aborted")
                return
            if request.resource_type != "document":
                await route.continue_()
                return
            if block is None:
                if self.posts.person_drives and _is_a_pages_own(request):
                    # Where the person goes with their own hands, they may sign in (ADR-403):
                    # the context acts under their account there from now on.
                    await self.posts.stakes.grant_account(url)
                await self._forward_document(route)
                return
            await route.continue_()  # report-only: a non-public document, logged above
        except Exception as exc:
            # Fail CLOSED: a forwarded request on a guard failure could reach an
            # internal service; a blocked one only degrades the page. Nothing here
            # may raise again, or the request would stall unanswered.
            logger.warning(
                "browser_request_guard_failed",
                url_host=url_host(url),
                error_type=type(exc).__name__,
            )
            logger.debug("browser_error_detail", error=str(exc))
            browser_requests_blocked_total.labels(reason=GuardBlock.GUARD_ERROR.value).inc()
            await _abort(route, "blockedbyclient")

    def _held_back(self, request: Request, url: str) -> bool:
        """Whether the post net holds a request: one that carries something of the person."""
        of_act, page_url = self._origin_of(request)
        held = self.posts.holds(request, of_act=of_act, page_url=page_url)
        if held:
            browser_requests_blocked_total.labels(reason=GuardBlock.FORM_POST.value).inc()
            logger.info(
                "browser_send_held",
                url_host=url_host(url),
                resource_type=request.resource_type,
                of_act=of_act,
            )
        return held

    def _origin_of(self, request: Request) -> tuple[bool, str]:
        """Whether a request answers to the running act, and the address of the page it leaves.

        A document answers to the act when it comes from the page's own frame or the act's
        (the one ``begin_act`` named); any other frame — a tracker's hidden one, even inside
        the act's — posts on its own. A script's send answers to it from those same frames,
        while they still show the document the act began on: what the next page sends as it
        loads is the next page's. A tab not born yet (a popup's first request has no frame)
        answers to the act that opened it.
        """
        from playwright.async_api import Error as PlaywrightError

        try:
            frame = request.frame
        except PlaywrightError:
            return True, ""
        own = frame.parent_frame is None or frame is self._act_frame
        if own and request.resource_type != "document":
            own = urldefrag(frame.url)[0] in self._act_addresses
        return own, frame.page.url

    async def on_websocket(self, websocket: WebSocketRoute) -> None:
        """Connect a public WebSocket to its server; close any other before its handshake."""
        url = websocket.url
        try:
            allowed = await self._policy.destination_is_public(url)
        except Exception as exc:
            # Fail CLOSED, whatever the enforcement mode, like a request.
            logger.warning(
                "browser_websocket_guard_failed",
                url_host=url_host(url),
                error_type=type(exc).__name__,
            )
            browser_requests_blocked_total.labels(reason=GuardBlock.GUARD_ERROR.value).inc()
            await websocket.close(code=1008, reason="blocked by the browser policy")
            return
        if not allowed and not self._enforce:
            logger.warning("browser_websocket_ssrf_report_only", url_host=url_host(url))
            allowed = True
        if allowed:
            websocket.connect_to_server()
            return
        browser_requests_blocked_total.labels(reason=GuardBlock.WEBSOCKET.value).inc()
        logger.warning("browser_websocket_blocked", url_host=url_host(url))
        await websocket.close(code=1008, reason="blocked by the browser policy")

    async def _judge(self, url: str) -> GuardBlock | None:
        if urlparse(url).scheme.lower() in BROWSER_BLOCKED_SCHEMES:
            return GuardBlock.SCHEME
        if not await self._policy.destination_is_public(url):
            return GuardBlock.DESTINATION
        return None

    def _refuse(self, route: Route, block: GuardBlock, url: str) -> bool:
        """Count and log a refusal; False when report-only lets it through."""
        if block is not GuardBlock.SCHEME and not self._enforce:
            logger.warning(
                "browser_request_ssrf_report_only",
                url_host=url_host(url),
                reason=block.value,
                resource_type=route.request.resource_type,
            )
            return False
        logger.warning(
            "browser_request_blocked",
            url_host=url_host(url),
            reason=block.value,
            resource_type=route.request.resource_type,
        )
        self._remember(route, block)
        return True

    def _remember(self, route: Route, block: GuardBlock) -> None:
        """Count a refusal; a refused MAIN-frame document is remembered for its page.

        A sub-frame's document never stands for its page. A popup's first request comes
        before its frame exists (Playwright then raises): its refusal waits for the tab.
        """
        from playwright.async_api import Error as PlaywrightError

        browser_requests_blocked_total.labels(reason=block.value).inc()
        request = route.request
        if request.resource_type != "document" or not request.is_navigation_request():
            return
        reason = (
            BrowserRefusalReason.DOWNLOAD_REFUSED
            if block is GuardBlock.DOWNLOAD
            else BrowserRefusalReason.BLOCKED_URL
        )
        try:
            frame = request.frame
        except PlaywrightError:
            self._unborn_refusal = reason
            return
        if frame.parent_frame is None:
            self._refusals[frame.page] = reason

    async def _forward_document(self, route: Route) -> None:
        """Fetch a document without following redirects, judging the next hop first."""
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError

        request = route.request
        try:
            response = await route.fetch(
                max_redirects=0, timeout=settings.browser_page_load_timeout_seconds * 1000
            )
        except Exception as exc:
            # The site failed (unreachable, reset, too slow): a network failure the
            # page reports as such, never a guard refusal.
            logger.info(
                "browser_document_fetch_failed",
                url_host=url_host(request.url),
                error_type=type(exc).__name__,
            )
            await _abort(route, "timedout" if isinstance(exc, PlaywrightTimeoutError) else "failed")
            return
        location = response.headers.get("location")
        relaunch: _Relaunch | None = None
        if response.status in _REDIRECT_STATUSES and location:
            next_hop = urljoin(request.url, location)
            block = await self._judge(next_hop)
            # A blocked scheme keeps its own reason: it is refused in every mode.
            reason = GuardBlock.SCHEME if block is GuardBlock.SCHEME else GuardBlock.REDIRECT
            if block is not None and self._refuse(route, reason, next_hop):
                await _abort(route, "blockedbyclient")
                return
            relaunch = _relaunched(request.method, response, next_hop)
        elif is_download(response.headers):
            # Files are refused whatever the enforcement mode: nothing the agent can
            # read comes of one, and a stranger's file would land on the disk.
            logger.info("browser_download_refused", url_host=url_host(request.url))
            self._remember(route, GuardBlock.DOWNLOAD)
            await _abort(route, "blockedbyclient")
            return
        try:
            if relaunch is not None:
                await route.fulfill(status=200, headers=relaunch.headers, body=relaunch.body)
            else:
                await route.fulfill(response=response)
        except PlaywrightError as exc:
            # The page went away while its document was fetched; nothing waits for it.
            logger.debug("browser_document_unanswered", error_type=type(exc).__name__)
            await _abort(route, "failed")


def _is_a_pages_own(request: Request) -> bool:
    """Whether a document is a page's own, not a frame's inside it (a tab not born yet is)."""
    from playwright.async_api import Error as PlaywrightError

    try:
        return request.frame.parent_frame is None
    except PlaywrightError:
        return True


@dataclass(frozen=True)
class _Relaunch:
    """A judged redirect handed back as a document that replaces itself with its next hop."""

    headers: dict[str, str]
    body: str


def _relaunched(method: str, response: APIResponse, next_hop: str) -> _Relaunch | None:
    """A judged redirect, handed back so that the browser's next request is routed again.

    A fulfilled redirect is followed by Chromium WITHOUT routing the next hop (Playwright
    routes a chain's first address only), so a later hop escaped the guard; and on some
    sites the next hop was never sent at all (Google's, measured 2026-12-07). A document
    that replaces itself at once starts a NEW navigation: routed, fetched and judged like
    the first, hop by hop. The redirect's cookies ride along; no history entry is added.

    Args:
        method: The method of the request answered by the redirect.
        response: The redirect, fetched without being followed.
        next_hop: Its ``Location``, absolute, already judged.

    Returns:
        The document to answer with; None when the redirect keeps its method (a 307 or 308
        of a POST, which a navigation cannot repeat) or leaves the web (an app's own
        scheme): then it is fulfilled as it came.
    """
    if urlparse(next_hop).scheme.lower() not in _RELAUNCHED_SCHEMES:
        return None
    if response.status not in _FOLLOWED_BY_GET and method != "GET":
        return None
    headers = {"content-type": "text/html; charset=utf-8", "cache-control": "no-store"}
    cookies = response.headers.get("set-cookie")
    if cookies:
        headers["set-cookie"] = cookies  # Playwright joins several by a line break
    # One JSON string literal; ``<`` escaped so that no markup can close the script.
    target = json.dumps(next_hop).replace("<", "\\u003c")
    return _Relaunch(headers, f"<!doctype html><script>location.replace({target})</script>")


async def _abort(route: Route, error_code: str) -> None:
    """Abort a request whose page may already be gone: then nothing is left to answer."""
    from playwright.async_api import Error as PlaywrightError

    try:
        await route.abort(error_code)
    except PlaywrightError as exc:
        logger.debug("browser_route_already_settled", error_type=type(exc).__name__)
