"""Real-browser harness for the browser-control suites.

A loopback corpus server plays three hosts. ``127.0.0.1`` is the public site the agent
browses; ``127.0.0.3`` is another public site (a widget a page frames); ``127.0.0.2`` is
an internal service the browser must never reach. The pool's
DNS verdict is replaced by that table, so every SSRF decision LIA takes runs on a real
Chromium request, and the internal server's hit list says whether a request got through.

Pages live in ``tests/fixtures/browser_corpus``; ``{{PUBLIC}}``, ``{{WIDGET}}`` and
``{{INTERNAL}}`` in a page are replaced by the three base URLs when it is served. Dynamic routes cover what a
static file cannot: redirects, slow answers, a held long-poll, downloads and cookies.
"""

from __future__ import annotations

import asyncio
import gzip
import re
import threading
import time
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlparse

import pytest

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.infrastructure.browser import coordination
from src.infrastructure.browser.models import BrowserSessionInfo
from src.infrastructure.browser.page_view import REF_FORMAT
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.security import BrowserSecurityPolicy, ContextNetworkGuard
from src.infrastructure.browser.server import ServiceConfig, serve
from src.infrastructure.browser.session import BrowserSession
from src.infrastructure.utils.url_validation import UrlValidationResult

CORPUS_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "browser_corpus"
PUBLIC_HOST = "127.0.0.1"
INTERNAL_HOST = "127.0.0.2"
WIDGET_HOST = "127.0.0.3"
LONGPOLL_HOLD_SECONDS = 15.0

type _Role = Literal["public", "widget", "internal"]
type _Query = Mapping[str, list[str]]

#: A reference as an AI snapshot writes it: ``[ref=e12]``.
_AI_REF = re.compile(rf"\[ref=({REF_FORMAT.pattern})\]")


@dataclass(frozen=True)
class _Response:
    """One HTTP answer of the corpus server."""

    status: int
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)


def _html(text: str) -> _Response:
    page = f"<!doctype html><html><head><meta charset='utf-8'><title>{text}</title></head>"
    page += f"<body><main><p>{text}</p></main></body></html>"
    return _Response(200, page.encode(), {"Content-Type": "text/html; charset=utf-8"})


def _first(query: _Query, name: str, default: str) -> str:
    values = query.get(name)
    return values[0] if values else default


class _CorpusHTTPServer(ThreadingHTTPServer):
    """A loopback HTTP server that knows which host it plays and who owns it."""

    daemon_threads = True

    def __init__(self, host: str, role: _Role, owner: CorpusServer) -> None:
        super().__init__((host, 0), _CorpusHandler)
        self.role: _Role = role
        self.owner = owner


class _CorpusHandler(BaseHTTPRequestHandler):
    """Hands every request to the corpus server that owns the socket."""

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler protocol
        self._answer("GET", b"")

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler protocol
        length = int(self.headers.get("Content-Length") or 0)
        self._answer("POST", self.rfile.read(length))

    def _answer(self, method: str, body: bytes) -> None:
        server = self.server
        if not isinstance(server, _CorpusHTTPServer):  # pragma: no cover - wiring
            raise TypeError("the corpus handler serves the corpus server only")
        # Header names are case-insensitive (RFC 9110): Chromium sends ``Cookie``, Playwright's
        # ``route.fetch`` sends ``cookie``. Handlers read them lower-cased.
        headers = {name.lower(): value for name, value in self.headers.items()}
        response = server.owner.respond(server.role, method, self.path, headers, body)
        try:
            self.send_response(response.status)
            for name, value in response.headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(response.body)))
            self.end_headers()
            self.wfile.write(response.body)
        except BrokenPipeError, ConnectionResetError:
            return  # The browser went away mid-answer (a navigation it abandoned).

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib name
        return


class CorpusServer:
    """Serves the corpus on the public host and an internal service on the other.

    Use as a context manager or call :meth:`start` / :meth:`stop`. Every request is
    recorded per host (``"<METHOD> <path>"``): ``internal_hits`` empty means the
    internal service was never reached.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._public_hits: list[str] = []
        self._internal_hits: list[str] = []
        self._widget_hits: list[str] = []
        self._stopping = threading.Event()
        self._servers: list[_CorpusHTTPServer] = []
        self._routes: dict[str, Callable[[_Query, str, Mapping[str, str], bytes], _Response]] = {
            "/redirect": self._redirect,
            "/api/results": self._results,
            "/slow": self._slow,
            "/longpoll": self._longpoll,
            "/beacon": lambda _q, _m, _h, _b: _Response(204),
            "/setcookie": self._set_cookie,
            "/echo": self._echo,
            "/download": self._download,
            "/gzip": self._gzip,
            "/typed": self._typed,
        }

    def __enter__(self) -> CorpusServer:
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.stop()

    def start(self) -> CorpusServer:
        """Bind the three hosts on free ports and serve them from daemon threads."""
        hosts: tuple[tuple[str, _Role], ...] = (
            (PUBLIC_HOST, "public"),
            (INTERNAL_HOST, "internal"),
            (WIDGET_HOST, "widget"),
        )
        for host, role in hosts:
            server = _CorpusHTTPServer(host, role, self)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self._servers.append(server)
        return self

    def stop(self) -> None:
        """Release held requests, then stop and close every server."""
        self._stopping.set()
        for server in self._servers:
            server.shutdown()
            server.server_close()
        self._servers.clear()

    @property
    def public_base(self) -> str:
        """``http://127.0.0.1:<port>`` of the public site."""
        return f"http://{PUBLIC_HOST}:{self._servers[0].server_address[1]}"

    @property
    def internal_base(self) -> str:
        """``http://127.0.0.2:<port>`` of the internal service."""
        return f"http://{INTERNAL_HOST}:{self._servers[1].server_address[1]}"

    @property
    def widget_base(self) -> str:
        """``http://127.0.0.3:<port>`` of the other public site."""
        return f"http://{WIDGET_HOST}:{self._servers[2].server_address[1]}"

    def public_url(self, path: str) -> str:
        """An absolute URL on the public site."""
        return f"{self.public_base}{path}"

    def internal_url(self, path: str) -> str:
        """An absolute URL on the internal service."""
        return f"{self.internal_base}{path}"

    @property
    def public_hits(self) -> list[str]:
        """Requests the public site received, oldest first."""
        with self._lock:
            return list(self._public_hits)

    @property
    def widget_hits(self) -> list[str]:
        """Requests the other public site received, oldest first."""
        with self._lock:
            return list(self._widget_hits)

    @property
    def internal_hits(self) -> list[str]:
        """Requests that reached the internal service, oldest first."""
        with self._lock:
            return list(self._internal_hits)

    @staticmethod
    def is_public(url: str) -> bool:
        """The verdict table that stands for DNS + private-address checks.

        Args:
            url: A URL the browser is about to request.

        Returns:
            True for http(s) URLs on the two public hosts only.
        """
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and parsed.hostname in (
            PUBLIC_HOST,
            WIDGET_HOST,
        )

    def respond(
        self, role: _Role, method: str, raw_path: str, headers: Mapping[str, str], body: bytes
    ) -> _Response:
        """Answer one request; the internal service answers everything with its secret."""
        with self._lock:
            hits = {"internal": self._internal_hits, "widget": self._widget_hits}
            hits.get(role, self._public_hits).append(f"{method} {raw_path}")
        parsed = urlparse(raw_path)
        if role == "internal":
            return _html(f"INTERNAL-SECRET {parsed.path}")
        route = self._routes.get(parsed.path)
        if route is not None:
            return route(parse_qs(parsed.query), method, headers, body)
        return self._static(parsed.path)

    def _static(self, path: str) -> _Response:
        name = path.strip("/") or "catalogue"
        for candidate, content_type in (
            (CORPUS_DIR / f"{name}.html", "text/html; charset=utf-8"),
            (CORPUS_DIR / name, "text/javascript; charset=utf-8"),
        ):
            if candidate.is_file() and candidate.parent == CORPUS_DIR:
                text = candidate.read_text(encoding="utf-8")
                text = text.replace("{{PUBLIC}}", self.public_base)
                text = text.replace("{{INTERNAL}}", self.internal_base)
                text = text.replace("{{WIDGET}}", self.widget_base)
                return _Response(200, text.encode(), {"Content-Type": content_type})
        return _Response(404, b"not found", {"Content-Type": "text/plain"})

    def _redirect(self, query: _Query, *_: object) -> _Response:
        status = int(_first(query, "status", "302"))
        return _Response(status, headers={"Location": _first(query, "to", "/catalogue")})

    def _results(self, query: _Query, *_: object) -> _Response:
        time.sleep(int(_first(query, "ms", "800")) / 1000)
        return _Response(
            200, "Résultats chargés : 12 offres".encode(), {"Content-Type": "text/plain"}
        )

    def _slow(self, query: _Query, *_: object) -> _Response:
        time.sleep(int(_first(query, "ms", "1500")) / 1000)
        return _html("Page lente")

    def _longpoll(self, *_: object) -> _Response:
        self._stopping.wait(LONGPOLL_HOLD_SECONDS)
        return _Response(200, b"{}", {"Content-Type": "application/json"})

    def _set_cookie(self, *_: object) -> _Response:
        return _Response(302, headers={"Location": "/echo", "Set-Cookie": "sid=abc; Path=/"})

    def _echo(
        self, _query: _Query, method: str, headers: Mapping[str, str], body: bytes
    ) -> _Response:
        cookie = headers.get("cookie") or "none"
        return _html(f"ECHO method={method} body={body.decode(errors='replace')} cookie={cookie}")

    def _download(self, *_: object) -> _Response:
        return _Response(
            200,
            b"%PDF-1.4 facture",
            {
                "Content-Type": "application/pdf",
                "Content-Disposition": "attachment; filename=facture.pdf",
            },
        )

    def _typed(self, query: _Query, *_: object) -> _Response:
        content_type = _first(query, "t", "")
        headers = {"Content-Type": content_type} if content_type else {}
        return _Response(200, b"TYPED-BODY", headers)

    def _gzip(self, *_: object) -> _Response:
        page = _html("GZIP-OK").body
        return _Response(
            200, gzip.compress(page), {"Content-Type": "text/html", "Content-Encoding": "gzip"}
        )


class FakeCoordination:
    """In-memory stand-in for the Redis coordination the pool calls.

    Every call waits ``latency`` seconds like a network round trip; ``previous``
    hands a scope its recovery record the way Redis would after another worker. Its
    ``records`` play the registry: a claim takes a scope over from its holder (whose
    renewals then answer « not yours »), a release by the holder removes it, and the
    live keys are the scopes a record names.
    """

    def __init__(self, latency: float = 0.0) -> None:
        self.latency = latency
        self.previous: dict[BrowserScope, BrowserSessionInfo] = {}
        #: Scopes another owner took: their renewals answer « not yours ».
        self.taken: set[BrowserScope] = set()
        #: The live record of each scope: its holder's token is its ``session_id``.
        self.records: dict[BrowserScope, BrowserSessionInfo] = {}

    async def reserve(
        self, scope: BrowserScope, info: BrowserSessionInfo
    ) -> BrowserSessionInfo | None:
        await self._wait()
        previous = self.previous.pop(scope, None) or self.records.get(scope)
        self.records[scope] = info
        return previous

    async def renew(self, scope: BrowserScope, token: str, *, active: bool = False) -> bool:
        await self._wait()
        record = self.records.get(scope)
        return scope not in self.taken and (record is None or record.session_id == token)

    async def update(self, scope: BrowserScope, info: BrowserSessionInfo) -> bool:
        await self._wait()
        return True

    async def release(self, scope: BrowserScope, token: str) -> None:
        await self._wait()
        record = self.records.get(scope)
        if record is not None and record.session_id == token:
            del self.records[scope]

    async def live_scope_keys(self) -> frozenset[str]:
        await self._wait()
        return frozenset(scope.key for scope in self.records)

    async def _wait(self) -> None:
        if self.latency:
            await asyncio.sleep(self.latency)

    def install(self, monkeypatch: pytest.MonkeyPatch) -> FakeCoordination:
        """Route the pool's coordination calls here for the test's duration."""
        for name in ("reserve", "renew", "update", "release", "live_scope_keys"):
            monkeypatch.setattr(coordination, name, getattr(self, name))
        return self


def open_guard() -> ContextNetworkGuard:
    """A real network guard that calls every destination public.

    For sessions built on mock contexts, where no request ever leaves: the
    session's post-action checks run their true code and find nothing to refuse.
    """

    async def everything_public(url: str) -> UrlValidationResult:
        return UrlValidationResult(valid=True, url=url, resolved_ips=("203.0.113.7",))

    guard = ContextNetworkGuard(
        BrowserSecurityPolicy(destination_check=everything_public), enforce=True
    )
    guard.websockets_routed = True  # as ``guard_context`` leaves a new context's guard
    return guard


async def recorded_events(session: BrowserSession, frame: int = 0) -> list[str]:
    """What ``recorder.js`` saw reach the page: ``"<type>:<data-id>"`` per click, input, change.

    Args:
        session: A session whose page loaded a corpus page.
        frame: The frame to read, 0 for the page itself.

    Returns:
        The recorded events, in order.
    """
    assert session.page is not None
    events = await session.page.frames[frame].evaluate("() => window.__lia_events || []")
    return [str(event) for event in events]


def refs_on(snapshot: str, element: str) -> list[str]:
    """The references of every line that shows ``element`` as Playwright writes it.

    Args:
        snapshot: A page view or snapshot.
        element: The start of the element's line: its role, then its quoted name when it has
            one (``'button "Ajouter au panier"'``; ``"textbox [ref="`` for an unnamed field).

    Returns:
        Their references, in page order.
    """
    return [
        match.group(1)
        for line in snapshot.splitlines()
        if line.strip().removeprefix("- ").startswith(element) and (match := _AI_REF.search(line))
    ]


def ref_for(snapshot: str, label: str, role: str | None = None) -> str:
    """The reference of the element shown with ``label`` (and ``role``).

    Args:
        snapshot: A page view or snapshot.
        label: The element's accessible name, exactly as the snapshot quotes it.
        role: Its role, when the label alone is ambiguous.

    Returns:
        The reference, as Playwright writes it (``e12``, ``f1e3``).

    Raises:
        LookupError: When no line shows that element with a reference.
    """
    quoted = f'"{label}"'
    for line in snapshot.splitlines():
        if quoted not in line or (role is not None and f"{role} {quoted}" not in line):
            continue
        if match := _AI_REF.search(line):
            return match.group(1)
    raise LookupError(f"no ref for {role or 'element'} {quoted}")


#: How long a starting browser service may take to publish its address.
SERVICE_PUBLISH_WAIT_SECONDS = 30.0


@asynccontextmanager
async def browser_service(endpoint: Path) -> AsyncIterator[str]:
    """The browser service on loopback until the block ends; the address it published.

    Args:
        endpoint: Where it publishes its address (the pools read it there).

    Yields:
        The published address.
    """
    config = ServiceConfig(
        endpoint_file=endpoint,
        host="127.0.0.1",
        port=0,
        # In the API container Chromium has no sandbox: the service's seccomp profile is the
        # deployment's, measured on its own container (ADR-059 (h)).
        sandbox=False,
        proxy=None,
        executable=settings.browser_chromium_executable,
    )
    task = asyncio.create_task(serve(config))
    try:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + SERVICE_PUBLISH_WAIT_SECONDS
        while not endpoint.exists():
            if task.done():
                task.result()  # the service failed: say why
            if loop.time() > deadline:
                raise TimeoutError("the browser service published no address")
            await asyncio.sleep(0.1)
        yield endpoint.read_text(encoding="utf-8")
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def start_real_pool(corpus: CorpusServer, monkeypatch: pytest.MonkeyPatch) -> BrowserPool:
    """A launched BrowserPool whose SSRF verdicts follow the corpus table.

    Args:
        corpus: The running corpus server (its table says which host is public).
        monkeypatch: The test's monkeypatch, which restores every seam afterwards.

    Returns:
        A healthy pool driving the deployment's Chromium (settings) or Playwright's own.
    """

    async def destination_check(url: str) -> UrlValidationResult:
        if corpus.is_public(url):
            return UrlValidationResult(valid=True, url=url, resolved_ips=(PUBLIC_HOST,))
        return UrlValidationResult(valid=False, url=url, error="not a public destination")

    async def no_recovery(scope: BrowserScope) -> str | None:
        return None

    pool = BrowserPool(security=BrowserSecurityPolicy(destination_check=destination_check))
    monkeypatch.setattr(pool, "_get_recovery_url", no_recovery)
    await pool.initialize()
    if not pool.is_healthy:
        raise RuntimeError("the real-browser harness could not launch Chromium")
    return pool
