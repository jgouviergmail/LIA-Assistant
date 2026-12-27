"""A logical browser session moves between workers WITH its page (ADR-059 amendment (i)).

Production runs several workers, and each request of a discussion may reach any of them. The
browser service (amendment (h)) keeps every context in ONE shared browser that every worker's
connection sees (measured on Playwright 1.63, 2026-12-06): another connection lists a context,
drives its page, and two connections' routes chain on it, each running in its own worker. A
worker that took a session over used to open a NEW context at the same address: a filled form,
a sign-in, an act held for the person's confirmation were lost — three confirmations in four,
with four workers.

- Every context carries its scope's MARK: a cookie on a reserved domain no request reaches
  (RFC 6761), read by any connection without a page, shown to no page of another site.
- A worker that claims a session another one holds asks it, on the cross-worker channel, to let
  go, waits for its word (bounded), then ADOPTS the marked context: its guard routes it, its
  listeners hear its tabs. Unanswered, it adopts all the same: the holder is gone (its routes
  left with its connection) or late (its routes still refuse what its own net never permitted,
  so nothing leaves that the new holder did not decide).
- The worker that lets go DETACHES: its routes and listeners leave the context, which it never
  closes — another worker drives it now.
- A marked context no live record names (its worker died without closing it) is closed by
  whichever worker's maintenance finds it. Its marks are read BEFORE the records: a claim always
  precedes its context, so a context marked before the read has its record in it.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Awaitable, Callable, Collection, Mapping
from contextlib import suppress
from typing import TYPE_CHECKING, Protocol

import structlog

from src.core.constants import (
    BROWSER_ACCOUNT_MARK_COOKIE,
    BROWSER_ACCOUNT_MARK_EVERYWHERE,
    BROWSER_HANDOFF_ACK_TTL_SECONDS,
    BROWSER_HANDOFF_MESSAGE_KIND,
    BROWSER_HANDOFF_POLL_SECONDS,
    BROWSER_HANDOFF_WAIT_SECONDS,
    BROWSER_OFFLINE_MARK_COOKIE,
    BROWSER_SCOPE_MARK_COOKIE,
    BROWSER_SCOPE_MARK_DOMAIN,
    REDIS_KEY_BROWSER_HANDOFF_PREFIX,
)
from src.infrastructure.browser import coordination
from src.infrastructure.browser.coordination import BrowserCoordinationUnavailable
from src.infrastructure.cache.invalidation import publish_message
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.observability.metrics_browser import (
    browser_pool_events_total,
    browser_sessions_active,
)

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Dialog, Download, Page

    from src.core.browser_scope import BrowserScope
    from src.infrastructure.browser.models import BrowserSessionInfo
    from src.infrastructure.browser.security import ContextNetworkGuard
    from src.infrastructure.browser.session import BrowserSession
    from src.infrastructure.browser.stakes import ContextStakes

logger = structlog.get_logger(__name__)

#: Where the mark is read: no request ever goes there (and the guard refuses the host).
_MARK_URL = f"http://{BROWSER_SCOPE_MARK_DOMAIN}/"


async def _write_mark(context: BrowserContext, name: str, value: str) -> None:
    await context.add_cookies(
        [{"name": name, "value": value, "domain": BROWSER_SCOPE_MARK_DOMAIN, "path": "/"}]
    )


async def _marks_of(context: BrowserContext) -> dict[str, str] | None:
    """Every mark a context carries; None when they could not be read (it is closing)."""
    try:
        cookies = await context.cookies(_MARK_URL)
    except Exception as exc:
        logger.debug("browser_mark_unreadable", error_type=type(exc).__name__)
        return None
    return {cookie["name"]: cookie["value"] for cookie in cookies}


async def mark(context: BrowserContext, scope_key: str) -> None:
    """Mark a new context with the scope it serves.

    Args:
        context: A context the pool just opened.
        scope_key: The scope's registry field (``BrowserScope.key``).
    """
    await _write_mark(context, BROWSER_SCOPE_MARK_COOKIE, scope_key)


async def mark_of(context: BrowserContext) -> str | None:
    """The scope a context serves, read from its mark.

    Args:
        context: Any context of the shared browser.

    Returns:
        Its scope key; None for an unmarked context, or one closing under the read.
    """
    return (await _marks_of(context) or {}).get(BROWSER_SCOPE_MARK_COOKIE)


async def bind_stakes(stakes: ContextStakes, context: BrowserContext, *, adopted: bool) -> None:
    """Keep the account a context acts under WITH it (ADR-059 amendment (k)).

    The sign-ins live in the context's cookies, so the sites they put under the person's
    account are marked beside them: a worker that adopts the context takes the mark up, and
    still asks before acting there. A mark that cannot be read puts every site under account.

    Args:
        stakes: What the context carries of the person, for the worker that holds it now.
        context: The context.
        adopted: Whether another worker held it before.
    """
    if adopted:
        marks = await _marks_of(context)
        stakes.restore(
            BROWSER_ACCOUNT_MARK_EVERYWHERE
            if marks is None
            else marks.get(BROWSER_ACCOUNT_MARK_COOKIE)
        )

    async def keep(account: str) -> None:
        await _write_mark(context, BROWSER_ACCOUNT_MARK_COOKIE, account)

    stakes.kept_by(keep)


async def marked_context(
    browser: Browser, scope_key: str, held: Collection[BrowserContext]
) -> BrowserContext | None:
    """The shared browser's context marked for ``scope_key`` that this worker does not hold.

    Args:
        browser: The worker's connection to the shared browser.
        scope_key: The scope taken over.
        held: The contexts this worker's sessions hold.

    Returns:
        The context to adopt; None when there is none (its holder closed it, or the browser
        restarted): the pool then opens a new one at the recovered address.
    """
    for context in list(browser.contexts):
        if context not in held and await mark_of(context) == scope_key:
            return context
    return None


def _now() -> float:
    """The wall clock every worker of the host reads the same: what a mark's instant is on."""
    return time.time()


async def mark_run(context: BrowserContext, seconds: float) -> None:
    """Mark a context lent for a run that reaches nothing with the instant its run may last until.

    Its own mark, never a scope's: a sweep closes a scope's context as soon as no live
    record names it, which would be under the run.

    Args:
        context: A context the pool just opened for such a run.
        seconds: How long the run may last from now, its grace included.
    """
    await _write_mark(context, BROWSER_OFFLINE_MARK_COOKIE, f"{_now() + seconds:.0f}")


def _run_is_over(until: str) -> bool:
    """Whether the run a mark was written for can no longer be alive.

    A mark that reads as no instant (not a number, or not a finite one) says nothing of a
    run that may be alive: kept on that doubt, its context would live as long as the
    browser.
    """
    try:
        instant = float(until)
    except ValueError:
        return True
    return not math.isfinite(instant) or instant < _now()


async def close_orphans(
    browser: Browser,
    held: Collection[BrowserContext],
    live: Callable[[], Awaitable[frozenset[str]]],
) -> int:
    """Close the marked contexts nobody can be driving: their worker died without closing them.

    A session's context no live record names, and the context of a run that reaches nothing
    once the instant its run may last until has passed (ADR-370 amendment 2026-12-24).

    Args:
        browser: The worker's connection to the shared browser.
        held: The contexts this worker's sessions hold (never closed here).
        live: Reads the scope keys a live record names, called AFTER the marks are read.

    Returns:
        How many contexts were closed.
    """
    marked: list[tuple[BrowserContext, str]] = []
    over: list[BrowserContext] = []
    for context in list(browser.contexts):
        marks = {} if context in held else await _marks_of(context) or {}
        if BROWSER_OFFLINE_MARK_COOKIE in marks:
            if _run_is_over(marks[BROWSER_OFFLINE_MARK_COOKIE]):
                over.append(context)
        elif BROWSER_SCOPE_MARK_COOKIE in marks:
            marked.append((context, marks[BROWSER_SCOPE_MARK_COOKIE]))
    scopes = await live() if marked else frozenset()
    over.extend(context for context, key in marked if key not in scopes)
    for context in over:
        with suppress(Exception):
            await context.close()
    return len(over)


def _ack_key(scope_key: str, asker: str) -> str:
    return f"{REDIS_KEY_BROWSER_HANDOFF_PREFIX}{scope_key}:{asker}"


async def ask_to_let_go(scope_key: str, holder: str, asker: str) -> bool:
    """Ask the worker holding a session to let its context go, and wait for its word.

    Args:
        scope_key: The scope taken over.
        holder: The worker the previous record named.
        asker: This worker.

    Returns:
        Whether the holder said it let go within ``BROWSER_HANDOFF_WAIT_SECONDS``. A silence
        is no refusal: the caller adopts all the same (see the module docstring).
    """
    try:
        receivers = await publish_message(
            BROWSER_HANDOFF_MESSAGE_KIND, {"scope": scope_key, "holder": holder, "asker": asker}
        )
        if not receivers:
            return False
        redis = await get_redis_cache()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + BROWSER_HANDOFF_WAIT_SECONDS
        while loop.time() < deadline:
            if await redis.getdel(_ack_key(scope_key, asker)):
                return True
            await asyncio.sleep(BROWSER_HANDOFF_POLL_SECONDS)
    except Exception as exc:
        logger.warning("browser_handoff_unanswered", error_type=type(exc).__name__)
    return False


async def acknowledge(scope_key: str, asker: str) -> None:
    """Tell the worker that took a session over that its context is free to adopt.

    Args:
        scope_key: The scope handed over.
        asker: The worker that asked.
    """
    redis = await get_redis_cache()
    await redis.set(_ack_key(scope_key, asker), "1", ex=BROWSER_HANDOFF_ACK_TTL_SECONDS)


def handoff_of(message: Mapping[str, object]) -> tuple[str, str, str] | None:
    """The scope, holder and asker a handoff message names; None for a malformed one."""
    parts = (message.get("scope"), message.get("holder"), message.get("asker"))
    if all(isinstance(part, str) and part for part in parts):
        scope, holder, asker = (str(part) for part in parts)
        return scope, holder, asker
    return None


class _Host(Protocol):
    """What a session offers the handover: its context, its tabs and its listeners."""

    context: BrowserContext
    page: Page | None
    context_lost: bool
    lost: bool
    _guard: ContextNetworkGuard
    _tabs: list[Page]
    _popup_handler_registered: bool

    def _watch(self, page: Page) -> None: ...

    def _register_popup_handler(self) -> None: ...

    def _on_download(self, download: Download) -> None: ...

    async def _on_dialog(self, dialog: Dialog) -> None: ...

    def _on_tab_closed(self, page: Page) -> None: ...

    def _on_crash(self, page: Page) -> None: ...

    async def _handle_new_page(self, new_page: Page) -> None: ...

    def _on_context_closed(self, context: BrowserContext) -> None: ...


class SessionHandover:
    """How a session takes up a context another worker held, and lets its own go."""

    def adopt_pages(self: _Host, current_url: str | None) -> None:
        """Hear the tabs an adopted context has open; the current one shows ``current_url``.

        Args:
            current_url: The address the previous holder last published.
        """
        for page in self.context.pages:
            if not page.is_closed():
                self._watch(page)
        self._register_popup_handler()
        showing = [page for page in self._tabs if page.url == current_url]
        candidates = showing or self._tabs
        self.page = candidates[-1] if candidates else None

    async def detach(self: _Host) -> None:
        """Let the context go without closing it: another worker drives it now.

        The session object stays behind for whoever still holds it (a task, a live view):
        marked ``lost``, every later action on it refuses, a live view ends.
        """
        self.lost = True
        self.context.remove_listener("close", self._on_context_closed)
        if self._popup_handler_registered:
            self.context.remove_listener("page", self._handle_new_page)
            self._popup_handler_registered = False
        for page in self._tabs:  # what ``_watch`` registered, each by its name
            page.remove_listener("download", self._on_download)
            page.remove_listener("dialog", self._on_dialog)
            page.remove_listener("close", self._on_tab_closed)
            page.remove_listener("crash", self._on_crash)
        self._tabs.clear()
        self.page = None
        with suppress(Exception):
            await self.context.unroute_all(behavior="ignoreErrors")

    async def guard_websockets(self: _Host) -> None:
        """Route an adopted context's WebSockets once its previous holder's connection ended."""
        await self._guard.route_websockets(self.context)

    def _on_context_closed(self: _Host, _context: BrowserContext) -> None:
        """Closed under it (the service restarted, an orphan sweep): it serves no more."""
        self.context_lost = True


class _PoolHost(Protocol):
    """What a pool offers the handover: its browser, its sessions, its lock, its name."""

    _browser: Browser | None
    _sessions: dict[BrowserScope, BrowserSession]
    _session_info: dict[BrowserScope, BrowserSessionInfo]
    _lock: asyncio.Lock
    _worker_id: str
    _coordination_down: bool

    async def _detach_locked(self, scope: BrowserScope) -> None: ...

    async def _release_locked(self, scope: BrowserScope) -> None: ...

    def _coordination_failed(self, error: BrowserCoordinationUnavailable) -> None: ...


class PoolHandover:
    """How a pool takes up a session another worker held, and lets one go (its lock held)."""

    async def _adopted_locked(
        self: _PoolHost, scope: BrowserScope, holder: str | None
    ) -> BrowserContext | None:
        """The context the session's previous holder showed, once it let go (ADR-059 (i)).

        Args:
            scope: The session taken over.
            holder: The worker its previous record named; None for a new session.

        Returns:
            The marked context to adopt; None to open a new one.
        """
        if holder is None or self._browser is None:
            return None
        if holder != self._worker_id:
            await ask_to_let_go(scope.key, holder, self._worker_id)
        held = [session.context for session in self._sessions.values()]
        context = await marked_context(self._browser, scope.key, held)
        if context is not None:
            browser_pool_events_total.labels(event="session_adopted").inc()
        return context

    async def _settle_unowned_locked(self: _PoolHost, scope: BrowserScope) -> None:
        """A session this worker no longer owns: let go, or retired when nobody can hold it.

        Another worker's record naming the scope means that worker may be driving its
        page: the session is let go, its context left open (:meth:`_detach_locked`). No
        live record (forgotten, expired, opened offline) means nobody can: a context is
        adopted only from the holder a record names, so it is retired now, as
        ``forget_browser_sessions`` promises. A registry that cannot be read proves
        nothing: the context is then left to the orphan sweep.

        Args:
            scope: The session this worker no longer owns.
        """
        try:
            named = scope.key in await coordination.live_scope_keys()
        except BrowserCoordinationUnavailable as exc:
            self._coordination_failed(exc)
            named = True
        if named:
            await self._detach_locked(scope)
        else:
            await self._release_locked(scope)

    async def _detach_locked(self: _PoolHost, scope: BrowserScope) -> None:
        """Let a session another worker took over go, its context left open for that worker.

        A session a task (or a live view) still holds is detached — its routes and listeners
        leave, it is marked lost — but stays known here until it is free: the task's next act
        meets ``SESSION_MOVED`` and ends, as a lost lease does, instead of taking the page back.
        """
        session = self._sessions.get(scope)
        if session is None:
            return
        await session.detach()
        if session.task_lock.locked():
            return
        self._sessions.pop(scope, None)
        self._session_info.pop(scope, None)
        browser_sessions_active.dec()
        browser_pool_events_total.labels(event="session_handed_over").inc()
        logger.info(
            "browser_session_handed_over",
            user_id=str(scope.owner_id),
            runtime_id=str(scope.runtime_id),
        )

    async def _on_handoff(self: _PoolHost, message: Mapping[str, object]) -> None:
        """Another worker took over a session this one holds: let its context go, say so."""
        handoff = handoff_of(message)
        if handoff is None or handoff[1] != self._worker_id:
            return
        scope_key, _holder, asker = handoff
        async with asyncio.timeout(BROWSER_HANDOFF_ACK_TTL_SECONDS), self._lock:
            for scope in [scope for scope in self._sessions if scope.key == scope_key]:
                await self._detach_locked(scope)
        await acknowledge(scope_key, asker)

    async def _close_orphans(self: _PoolHost) -> None:
        """Close the contexts a worker left behind when it died (ADR-059 amendment (i))."""
        if self._browser is None or self._coordination_down:
            return
        held = [session.context for session in self._sessions.values()]
        try:
            closed = await close_orphans(self._browser, held, coordination.live_scope_keys)
        except Exception as exc:
            logger.warning("browser_orphan_sweep_failed", error_type=type(exc).__name__)
            return
        if closed:
            browser_pool_events_total.labels(event="orphan_closed").inc(closed)
            logger.info("browser_orphans_closed", count=closed)


__all__ = [
    "PoolHandover",
    "SessionHandover",
    "acknowledge",
    "ask_to_let_go",
    "close_orphans",
    "handoff_of",
    "mark",
    "mark_of",
    "marked_context",
]
