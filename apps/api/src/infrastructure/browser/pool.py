"""
Browser session pool with cross-worker recovery via Redis.

Manages Playwright browser instances and sessions with:
- Module-level singleton (pattern: infrastructure/cache/redis.py)
- Atomic logical-session coordination and ownership fencing via Redis
- Cross-worker session recovery via Redis metadata
- Bounded logical/local session counts and recovery metadata
- Worker-owned idle session cleanup
- A full pool yields its longest-idle session; a task in progress holds a lease
- A dead browser is relaunched on demand, an unused one stops (ADR-059 amendment (e))

Phase: evolution F7 — Browser Control (Playwright)
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import structlog

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.core.constants import (
    BROWSER_COORDINATION_TIMEOUT_SECONDS,
    BROWSER_HANDOFF_MESSAGE_KIND,
    BROWSER_RECOVERY_TITLE_MAX_CHARS,
    BROWSER_RECOVERY_URL_MAX_CHARS,
    BROWSER_SESSION_MAINTENANCE_INTERVAL_SECONDS,
    DEFAULT_USER_DISPLAY_TIMEZONE,
    REDIS_KEY_BROWSER_SESSION_PREFIX,
)
from src.core.i18n import get_locale_for_language
from src.infrastructure.browser import coordination, handover, offline
from src.infrastructure.browser.coordination import BrowserCoordinationUnavailable
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.launch import launch_chromium
from src.infrastructure.browser.models import BrowserSessionInfo
from src.infrastructure.browser.security import BrowserSecurityPolicy
from src.infrastructure.cache.invalidation import (
    register_message_kind,
    unregister_message_kind,
)
from src.infrastructure.observability.log_facts import url_host
from src.infrastructure.observability.metrics_browser import (
    browser_errors_total,
    browser_pool_events_total,
    browser_sessions_active,
)

if TYPE_CHECKING:
    from playwright.async_api import Browser, Playwright

    from src.infrastructure.browser.session import BrowserSession

logger = structlog.get_logger(__name__)

# Module-level singleton (pattern: infrastructure/cache/redis.py)
_browser_pool: BrowserPool | None = None
_browser_pool_start: asyncio.Task[None] | None = None
_browser_pool_lock = asyncio.Lock()


async def get_browser_pool() -> BrowserPool:
    """Return the browser pool singleton, created and launched on the first call.

    Returns:
        The pool. A launch that failed leaves it unhealthy — every session
        acquisition then refuses — until the process restarts.
    """
    global _browser_pool, _browser_pool_start
    async with _browser_pool_lock:
        if _browser_pool is None:
            _browser_pool = BrowserPool()
            _browser_pool_start = asyncio.create_task(_browser_pool.initialize())
        if _browser_pool_start is not None:
            # A request owns its wait, not the process-wide driver startup.
            await asyncio.shield(_browser_pool_start)
        return _browser_pool


def running_browser_pool() -> BrowserPool | None:
    """The pool this worker already started, None when it never browsed.

    Reads only: where :func:`get_browser_pool` launches the driver on a first call, a
    caller with something to tell a session that EXISTS starts nothing to say it.
    """
    return _browser_pool


async def close_browser_pool() -> None:
    """Shut down the browser pool and release all resources."""
    global _browser_pool, _browser_pool_start
    async with _browser_pool_lock:
        if _browser_pool_start is not None:
            await asyncio.shield(_browser_pool_start)
        if _browser_pool is not None:
            try:
                await _browser_pool.close()
            finally:
                _browser_pool = None
                _browser_pool_start = None


async def cleanup_browser_sessions() -> None:
    """Cleanup expired browser sessions if pool is initialized.

    Safe to call even when pool is not yet initialized (no-op).
    Registered as APScheduler job at startup — the leader election pattern
    requires all workers to have the job registered, but the pool may only
    be initialized on the worker that handles the first browser request.
    """
    if _browser_pool is not None and _browser_pool.is_healthy:
        await _browser_pool.cleanup_expired()


async def forget_browser_sessions(owner_id: uuid.UUID, runtime_id: uuid.UUID | None = None) -> None:
    """Retire owned recovery metadata and this worker's contexts without starting a browser.

    The caller has fenced new admissions. Other workers retire their contexts
    when they observe the missing registry field on renewal.
    """
    await coordination.forget(owner_id, runtime_id)
    if _browser_pool is not None:
        await _browser_pool.release_owned_sessions(owner_id, runtime_id)


def engine_user_agent(version: str) -> str:
    """The User-Agent desktop Chrome sends for the running engine's version.

    Chrome's reduced User-Agent names the major version alone and freezes the Linux
    platform; the engine's client hints (``sec-ch-ua``) name that same version, so the
    two agree, where a fixed string contradicts them after every engine update.

    Args:
        version: The engine's version (``browser.version``, e.g. ``156.0.8078.114``).

    Returns:
        The User-Agent string.
    """
    major = version.split(".", 1)[0]
    return (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
    )


class BrowserPool(handover.PoolHandover, offline.PoolOfflineRuns):
    """Manages Playwright browser instances and sessions.

    Provides session acquisition with global coordination via Redis,
    cross-worker recovery and idle cleanup, and lends a context that reaches
    nothing for a run of a page LIA wrote (``offline.PoolOfflineRuns``).
    """

    def __init__(self, security: BrowserSecurityPolicy | None = None) -> None:
        """Create an idle pool; :meth:`initialize` launches the browser.

        Args:
            security: The policy every context is guarded by; the deployment's
                SSRF validator unless a test hands its own destination table.
        """
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._sessions: dict[BrowserScope, BrowserSession] = {}
        self._session_info: dict[BrowserScope, BrowserSessionInfo] = {}
        self._maintenance_task: asyncio.Task[None] | None = None
        self._coordination_down = False
        self._lock = asyncio.Lock()
        self._healthy = False
        self._security = security or BrowserSecurityPolicy()
        self._pid = os.getpid()
        #: Who this pool is to the others: asked to let a session go when one takes it over.
        self._worker_id = uuid.uuid4().hex
        #: Set by :meth:`close`: an intended shutdown is never healed.
        self._closing = False
        #: When the browser was last launched or tried (monotonic); None: never, or stopped.
        self._launched_at: float | None = None

    @property
    def is_healthy(self) -> bool:
        """Whether the browser pool is initialized and healthy."""
        return self._healthy

    async def initialize(self) -> None:
        """Start Playwright and reach the Chromium the deployment declares.

        With a browser service (``BROWSER_SERVER_ENDPOINT_FILE``, ADR-059 amendment
        2026-12-06 (h)), the worker connects to its one sandboxed Chromium; without one, it
        launches its own, the images' Debian package (``launch.py``). A start that fails never
        crashes the caller: it stops the driver it started, is counted on the browser
        dashboard (``browser_errors_total{error_type="launch_failed"}``) and leaves the pool
        unhealthy, retried after the backoff.
        """
        mode = "service" if settings.browser_server_endpoint_file else "local"
        self._launched_at = time.monotonic()
        try:
            # Lazy import — Playwright may not be installed
            from playwright.async_api import async_playwright

            self._playwright = await async_playwright().start()
            self._browser = await _open_browser(self._playwright)
            self._browser.on("disconnected", self._on_disconnected)
            self._healthy = True
            register_message_kind(BROWSER_HANDOFF_MESSAGE_KIND, self._on_handoff)
            logger.info(
                "browser_pool_initialized",
                pid=self._pid,
                chromium=self._browser.version,
                mode=mode,
            )
        except asyncio.CancelledError:
            self._healthy = False
            await self._stop_driver()
            raise
        except Exception as e:
            self._healthy = False
            await self._stop_driver()
            browser_errors_total.labels(error_type="launch_failed").inc()
            logger.warning(
                "browser_pool_initialization_failed",
                error_type=type(e).__name__,
                pid=self._pid,
                mode=mode,
            )
            logger.debug("browser_error_detail", error=str(e))

    def _on_disconnected(self, browser: Browser) -> None:
        """The browser died (a crash, the OOM killer): the next request relaunches it."""
        if self._closing or browser is not self._browser:
            return
        self._healthy = False
        browser_pool_events_total.labels(event="browser_disconnected").inc()
        logger.warning("browser_disconnected", pid=self._pid)

    async def _ensure_browser_locked(self) -> None:
        """A dead, failed or stopped browser comes back, at most once per backoff delay.

        Its sessions died with it: they leave the pool and the registry first.

        Raises:
            BrowserRefusal: ``UNHEALTHY`` while the pool closes, while the backoff runs, or
                when the relaunch failed.
        """
        if self._closing:
            raise BrowserRefusal(BrowserRefusalReason.UNHEALTHY)
        if self._healthy and self._browser is not None and self._browser.is_connected():
            return
        since = None if self._launched_at is None else time.monotonic() - self._launched_at
        if since is not None and since < settings.browser_relaunch_backoff_seconds:
            raise BrowserRefusal(BrowserRefusalReason.UNHEALTHY)
        for scope in list(self._sessions):
            # A dead context cannot close cleanly; its registry record still goes.
            with suppress(Exception):
                await self._release_locked(scope)
        browser, self._browser = self._browser, None
        if browser is not None:
            with suppress(Exception):
                await browser.close()
        await self._stop_driver()
        await self.initialize()
        if not self._healthy:
            raise BrowserRefusal(BrowserRefusalReason.UNHEALTHY)
        browser_pool_events_total.labels(event="browser_relaunched").inc()

    async def _stop_driver(self) -> None:
        """Stop the Playwright driver a failed launch started.

        Its process would otherwise live as long as the worker, serving nothing.
        """
        if self._playwright is None:
            return
        try:
            await self._playwright.stop()
        except Exception as stop_error:
            # The launch failure is the signal already logged; a stop that fails
            # too must not mask it.
            logger.debug("browser_driver_stop_failed", error_type=type(stop_error).__name__)
        self._playwright = None

    async def acquire_session(
        self,
        scope: BrowserScope,
        user_language: str | None = None,
        user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    ) -> BrowserSession:
        """Acquire or create a browser session for this root runtime.

        Checks for existing local session first (fast path), then attempts
        cross-worker recovery via Redis metadata, or creates a new session.
        Global session count is coordinated via Redis to respect
        browser_max_concurrent_sessions across all workers; a full pool first yields
        its longest-idle session. A session past its navigation limit is recycled
        between two tasks, on the page it showed; a dead or stopped browser is
        relaunched (ADR-059 amendment 2026-12-06 (e)). The page a session resumes on
        loads outside the pool's lock, under the session's action lock.

        Args:
            scope: The owning account and immutable root runtime generation.
            user_language: User's language code (e.g., "fr", "en", "de"); the
                declared language when absent (ADR-323).
            user_timezone: User's timezone (e.g., "Europe/Paris").

        Returns:
            BrowserSession instance ready for use.

        Raises:
            BrowserRefusal: Capacity reached with no idle session to yield, the pool
                unhealthy, or a task's lease lost to another owner.
        """
        async with self._lock:
            await self._ensure_browser_locked()
            resume_url: str | None = None
            current = self._sessions.get(scope)
            if current is not None:
                if await self._owns_session(scope, active=True):
                    if not self._worn_out(current):
                        current.last_activity = time.monotonic()
                        await current.guard_websockets()
                        return current
                    resume_url = current.page.url if current.page is not None else None
                    browser_pool_events_total.labels(event="session_recycled").inc()
                    await self._release_locked(scope)
                elif current.task_lock.locked():
                    # A task's lease was lost to another owner: its later effects stop
                    # here rather than continue, silently, on a new page.
                    raise BrowserRefusal(BrowserRefusalReason.SESSION_MOVED)
                else:
                    # Another worker took it over: it may be driving this very page.
                    await self._detach_locked(scope)
            session, recovery_url = await self._admit_locked(scope, user_language, user_timezone)
            url = resume_url or recovery_url
            if url:
                # Free (the session is new): no action of this runtime meets a page
                # still loading, and no other person's admission waits for it.
                await session.action_lock.acquire()
        if url:
            try:
                await self._resume(session, url)
            finally:
                session.action_lock.release()
        return session

    def held_session(self, scope: BrowserScope) -> BrowserSession | None:
        """The session this worker holds for ``scope``, None when it holds none.

        Never opens one, and takes none over from another worker: what is read here is
        this worker's own page, as it stands.
        """
        return self._sessions.get(scope)

    async def _admit_locked(
        self, scope: BrowserScope, user_language: str | None, user_timezone: str
    ) -> tuple[BrowserSession, str | None]:
        """Admit a new session for ``scope`` (the lock held, the browser up).

        Returns:
            The session, and the address another worker's session was showing.
        """
        assert self._browser is not None
        # Redis fail-open retains availability, never an unbounded local pool.
        if len(self._sessions) >= settings.browser_max_concurrent_sessions:
            await self._yield_idle_locked()
        if len(self._sessions) >= settings.browser_max_concurrent_sessions:
            raise BrowserRefusal(BrowserRefusalReason.CAPACITY)

        # Claim BEFORE the awaited context allocation. The same-runtime transfer
        # preserves the logical-session contract and fences the previous owner.
        recovery_url, holder = await self._reserve_session_redis(scope)

        # Lazy import to avoid ModuleNotFoundError when browser_enabled=False
        from src.infrastructure.browser.session import BrowserSession

        # The browser speaks the person's locale ("fr" → "fr-FR"): the one
        # display-locale table, never a copy of it (ADR-323).
        browser_locale = get_locale_for_language(user_language)
        base_lang = browser_locale.split("-")[0]
        accept_lang = f"{browser_locale},{base_lang};q=0.9,en-US;q=0.8,en;q=0.7"

        # The page another worker showed is taken up whole (ADR-059 amendment (i)).
        context = await self._adopted_locked(scope, holder)
        adopted = context is not None
        if context is None:
            try:
                context = await self._browser.new_context(
                    user_agent=settings.browser_user_agent
                    or engine_user_agent(self._browser.version),
                    viewport={"width": 1280, "height": 720},
                    locale=browser_locale,
                    timezone_id=user_timezone,
                    color_scheme="light",
                    java_script_enabled=True,
                    extra_http_headers={"Accept-Language": accept_lang},
                    # A service worker answers requests out of the context's routing,
                    # and a download writes a stranger's file to the API's disk.
                    service_workers="block",
                    accept_downloads=False,
                )
            except BaseException:
                await self._discard_reservation(scope)
                raise
        try:
            # Every call the code leaves without a bound gets the action's.
            context.set_default_timeout(settings.browser_action_timeout_seconds * 1000)
            context.set_default_navigation_timeout(
                settings.browser_page_load_timeout_seconds * 1000
            )
            # Before any page opens: a popup is judged from its first request.
            guard = await self._security.guard_context(context, adopted=adopted)
            if not adopted:
                await handover.mark(context, scope.key)
            await handover.bind_stakes(guard.posts.stakes, context, adopted=adopted)
            if not await self._owns_session(scope):
                raise BrowserRefusal(BrowserRefusalReason.SESSION_MOVED)
        except BaseException:
            # Ownership has not reached a session yet. Even a cancelled
            # initialization must close the context it already allocated.
            try:
                await context.close()
            except BaseException as cleanup_error:
                logger.warning(
                    "browser_uninitialized_context_cleanup_failed",
                    error_type=type(cleanup_error).__name__,
                )
                logger.debug("browser_error_detail", error=str(cleanup_error))
            await self._discard_reservation(scope)
            raise

        session = BrowserSession(scope=scope, context=context, security=self._security, guard=guard)
        if adopted:
            session.adopt_pages(recovery_url)
            recovery_url = None  # its page is there: nothing to open again
        self._sessions[scope] = session
        browser_sessions_active.inc()
        self._ensure_maintenance()
        return session, recovery_url

    async def _resume(self, session: BrowserSession, url: str) -> None:
        """Open the page a session was showing (another worker's, or before its recycling)."""
        scope = session.scope
        try:
            await session.navigate(url)
            logger.info(
                "browser_session_recovered",
                user_id=str(scope.owner_id),
                runtime_id=str(scope.runtime_id),
                url_host=url_host(url),
            )
        except Exception as e:
            logger.warning(
                "browser_session_recovery_failed",
                user_id=str(scope.owner_id),
                runtime_id=str(scope.runtime_id),
                url_host=url_host(url),
                error_type=type(e).__name__,
            )
            logger.debug("browser_error_detail", error=str(e))

    async def _yield_idle_locked(self) -> None:
        """Retire the longest-idle session no task holds, once idle past the yield grace."""
        quiet_since = time.monotonic() - settings.browser_session_yield_after_seconds
        idle = [
            (session.quiet_since, scope)
            for scope, session in self._sessions.items()
            if not session.is_busy
            and not session.task_lock.locked()
            and session.quiet_since <= quiet_since
        ]
        if idle:
            _, scope = min(idle, key=lambda item: item[0])
            await self._release_locked(scope)
            browser_pool_events_total.labels(event="session_yielded").inc()

    @staticmethod
    def _worn_out(session: BrowserSession) -> bool:
        """Its context closed under it, or past its navigation limit and held by no task."""
        return session.context_lost or (
            session.navigation_count >= settings.browser_max_navigations_per_session
            and not session.task_lock.locked()
            and not session.is_busy
        )

    @asynccontextmanager
    async def leased(self, session: BrowserSession) -> AsyncIterator[None]:
        """Hold a task's session active while the task runs: a full pool never yields it.

        A renewal stamps its activity well within the yield grace. One that finds the
        session owned elsewhere marks it lost, and every later action refuses
        (``run_page_tool``). The heartbeat is owned here: stopped and awaited on exit.

        Args:
            session: The session the task drives.

        Yields:
            Nothing; the lease lasts as long as the block.
        """
        stop = asyncio.Event()

        async def heartbeat() -> None:
            interval = settings.browser_session_yield_after_seconds / 3
            while not stop.is_set():
                with suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=interval)
                if stop.is_set():
                    return
                try:
                    owned = await self._owns_session(session.scope, active=True)
                except Exception as exc:
                    # Not a verdict on ownership: the next renewal (or action) decides.
                    logger.warning("browser_lease_renewal_failed", error_type=type(exc).__name__)
                    continue
                if not owned:
                    session.lost = True
                    browser_pool_events_total.labels(event="lease_lost").inc()
                    logger.warning(
                        "browser_lease_lost",
                        user_id=str(session.scope.owner_id),
                        runtime_id=str(session.scope.runtime_id),
                    )
                    return

        beating = asyncio.create_task(heartbeat())
        try:
            yield
        finally:
            stop.set()
            await beating

    async def release_session(self, scope: BrowserScope) -> None:
        """Release and close one runtime's browser session.

        Args:
            scope: The account and generation whose session to release.
        """
        async with self._lock:
            await self._release_locked(scope)

    async def _release_locked(self, scope: BrowserScope) -> None:
        session = self._sessions.pop(scope, None)
        if session is None:
            return
        if session.lost:
            # Its page moved to another worker, which may be driving it (ADR-059 (i)):
            # forgotten here, never closed under that worker.
            self._session_info.pop(scope, None)
            browser_sessions_active.dec()
            return
        try:
            try:
                await session.close()
            except BaseException:
                await self._discard_reservation(scope)
                raise
            else:
                await self._remove_session_redis(scope)
        finally:
            self._session_info.pop(scope, None)
            browser_sessions_active.dec()
        logger.info(
            "browser_session_released",
            user_id=str(scope.owner_id),
            runtime_id=str(scope.runtime_id),
        )

    async def release_owned_sessions(
        self, owner_id: uuid.UUID, runtime_id: uuid.UUID | None = None
    ) -> None:
        """Close this owner's selected generation, or all on account erasure."""
        async with self._lock:
            scopes = [
                scope
                for scope in self._sessions
                if scope.owner_id == owner_id
                and (runtime_id is None or scope.runtime_id == runtime_id)
            ]
            failures: list[Exception] = []
            for scope in scopes:
                try:
                    await self._release_locked(scope)
                except Exception as exc:
                    failures.append(exc)
                    logger.warning("browser_session_close_failed", error_type=type(exc).__name__)
            if failures:
                raise failures[0]

    async def cleanup_expired(self) -> None:
        """Close the sessions idle past the timeout and the ones no live record names.

        A session another worker's record names is let go without closing its
        context, which that worker may be driving. Called periodically: by the
        pool's maintenance loop and by the scheduled ``cleanup_browser_sessions``.
        """
        timeout = settings.browser_session_timeout_seconds
        async with self._lock:
            for scope, session in list(self._sessions.items()):
                # Recheck under the same lock as acquire: an earlier idle
                # snapshot must not close a session somebody just refreshed.
                now = time.monotonic()
                idle = not session.is_busy and now - session.quiet_since > timeout
                # A card waiting for its person is activity: no other worker takes its place.
                waiting = session.awaiting_until > now
                if not await self._owns_session(scope, active=waiting):
                    await self._settle_unowned_locked(scope)
                elif idle:
                    await self._release_locked(scope)
                    logger.info(
                        "browser_session_retired",
                        user_id=str(scope.owner_id),
                        runtime_id=str(scope.runtime_id),
                        quiet_seconds=round(now - session.quiet_since),
                    )
                else:  # kept: its WebSockets are routed once their previous holder let go
                    await session.guard_websockets()

    def _ensure_maintenance(self) -> None:
        if not self._healthy:
            return
        if self._maintenance_task is None or self._maintenance_task.done():
            self._maintenance_task = asyncio.create_task(self._maintain())

    async def _maintain(self) -> None:
        """Every worker retires its own idle or superseded contexts, then its unused browser."""
        interval = min(
            BROWSER_SESSION_MAINTENANCE_INTERVAL_SECONDS,
            settings.browser_session_timeout_seconds / 3,
        )
        unused_since: float | None = None
        try:
            while self._browser is not None:
                await asyncio.sleep(interval)
                await self._close_orphans()
                if self._sessions or self._offline_runs:
                    unused_since = None
                    try:
                        await self.cleanup_expired()
                    except Exception as exc:
                        logger.warning(
                            "browser_pool_maintenance_failed", error_type=type(exc).__name__
                        )
                    continue
                unused_since = unused_since or time.monotonic()
                if time.monotonic() - unused_since >= settings.browser_idle_shutdown_seconds:
                    await self.stop_unused()
                    return
        finally:
            if self._maintenance_task is asyncio.current_task():
                self._maintenance_task = None

    async def stop_unused(self) -> None:
        """No session nor run for a whole delay: the worker's browser stops; a request relaunches it."""
        async with self._lock:
            if self._sessions or self._offline_runs or self._browser is None:
                return
            browser, self._browser = self._browser, None
            with suppress(Exception):
                await browser.close()
            await self._stop_driver()
            self._launched_at = None  # stopped on purpose: the next relaunch waits no backoff
        browser_pool_events_total.labels(event="browser_idle_shutdown").inc()
        logger.info("browser_idle_shutdown", pid=self._pid)

    async def close(self) -> None:
        """Shut down all sessions, the browser, and Playwright."""
        self._closing = True
        self._healthy = False
        unregister_message_kind(BROWSER_HANDOFF_MESSAGE_KIND, self._on_handoff)
        task, self._maintenance_task = self._maintenance_task, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        # Wait for an allocation already inside the lock, then drain its result
        # too. A snapshot taken before that allocation finished leaked a context.
        async with self._lock:
            failures: list[Exception] = []
            for scope in list(self._sessions):
                try:
                    await self._release_locked(scope)
                except Exception as exc:
                    failures.append(exc)
                    logger.warning("browser_session_close_failed", error_type=type(exc).__name__)
            if self._browser:
                browser = self._browser
                self._browser = None
                try:
                    await browser.close()
                except Exception as exc:
                    failures.append(exc)
                    logger.warning("browser_close_failed", error_type=type(exc).__name__)
            if self._playwright:
                playwright = self._playwright
                self._playwright = None
                try:
                    await playwright.stop()
                except Exception as exc:
                    failures.append(exc)
                    logger.warning("browser_driver_close_failed", error_type=type(exc).__name__)
            if failures:
                raise failures[0]
        logger.info("browser_pool_closed", pid=self._pid)

    # ========================================================================
    # Redis coordination (private methods)
    # ========================================================================

    def _coordination_failed(self, error: BrowserCoordinationUnavailable) -> None:
        if not self._coordination_down:
            self._coordination_down = True
            logger.warning(
                "browser_redis_coordination_failed",
                error_type=type(error.__cause__ or error).__name__,
            )
        logger.debug("browser_error_detail", error=str(error.__cause__ or error))

    async def _owns_session(self, scope: BrowserScope, *, active: bool = False) -> bool:
        info = self._session_info.get(scope)
        if info is None:
            return False
        try:
            owned = await coordination.renew(scope, info.session_id, active=active)
        except BrowserCoordinationUnavailable as exc:
            self._coordination_failed(exc)
            return True  # Intentional availability fallback, within the local cap.
        self._coordination_down = False
        return owned

    async def _discard_reservation(self, scope: BrowserScope) -> None:
        """Clean up an aborted admission without replacing its primary failure."""
        try:
            await self._remove_session_redis(scope)
        except BaseException as exc:
            logger.warning("browser_reservation_cleanup_failed", error_type=type(exc).__name__)
        finally:
            self._session_info.pop(scope, None)

    async def _get_recovery_url(self, scope: BrowserScope) -> str | None:
        """Check Redis for an existing session on another worker.

        Args:
            scope: The user to check for.

        Returns:
            The URL to recover to, or None if no existing session.
        """
        if scope.legacy_key is None:
            return None
        try:
            from src.infrastructure.cache.redis import get_redis_cache

            async with asyncio.timeout(BROWSER_COORDINATION_TIMEOUT_SECONDS):
                redis = await get_redis_cache()
                key = f"{REDIS_KEY_BROWSER_SESSION_PREFIX}{scope.legacy_key}"
                data = await redis.get(key)
            if data:
                info = json.loads(data)
                # No local session exists here. A restarted worker can reuse the
                # old PID, so PID equality says nothing about context ownership.
                url = info.get("current_url")
                return (
                    url
                    if isinstance(url, str) and len(url) <= BROWSER_RECOVERY_URL_MAX_CHARS
                    else None
                )
        except Exception as e:
            logger.warning("browser_redis_recovery_check_failed", error_type=type(e).__name__)
            logger.debug("browser_error_detail", error=str(e))
        return None

    async def _reserve_session_redis(self, scope: BrowserScope) -> tuple[str | None, str | None]:
        """Claim logical capacity before allocating a context, retaining a unique owner.

        Returns:
            The address to recover, and the worker that held the session (None: none did).
        """
        info = BrowserSessionInfo(
            session_id=str(uuid.uuid4()),
            user_id=str(scope.owner_id),
            runtime_id=scope.runtime_id,
            created_at=datetime.now(UTC),
            current_url=None,
            page_title=None,
            worker_pid=self._pid,
            navigation_count=0,
            worker_id=self._worker_id,
        )
        self._session_info[scope] = info
        try:
            previous = await coordination.reserve(scope, info)
        except BrowserCoordinationUnavailable as exc:
            self._coordination_failed(exc)
            previous = None
        except BrowserRefusal:
            self._session_info.pop(scope, None)
            raise
        except BaseException:
            await self._discard_reservation(scope)
            raise
        else:
            self._coordination_down = False
        holder = previous.worker_id if previous is not None else None
        if previous is not None:
            info.current_url, info.page_title = previous.current_url, previous.page_title
        elif not self._coordination_down:
            try:
                info.current_url = await self._get_recovery_url(scope)
            except asyncio.CancelledError:
                await self._discard_reservation(scope)
                raise
        return info.current_url, holder

    async def update_session_redis(self, scope: BrowserScope, url: str, title: str) -> None:
        """Update session metadata in Redis after navigation.

        Args:
            scope: The session owner.
            url: The current page URL.
            title: The current page title.
        """
        async with self._lock:
            info = self._session_info.get(scope)
            if info is None:
                return
            session = self._sessions.get(scope)
            updated = info.model_copy(
                update={
                    # A cut signed URL is a different request: omit recovery
                    # rather than silently navigating a truncated destination.
                    "current_url": url if len(url) <= BROWSER_RECOVERY_URL_MAX_CHARS else None,
                    "page_title": title[:BROWSER_RECOVERY_TITLE_MAX_CHARS],
                    "navigation_count": (
                        session.navigation_count if session is not None else info.navigation_count
                    ),
                }
            )
            try:
                owned = await coordination.update(scope, updated)
            except BrowserCoordinationUnavailable as exc:
                self._coordination_failed(exc)
                return
            self._coordination_down = False
            if owned:
                self._session_info[scope] = updated
            else:
                # The navigation already happened. Retire the stale context;
                # never replace the newer owner's facts or retry the action.
                await self._release_locked(scope)

    async def _remove_session_redis(self, scope: BrowserScope) -> None:
        """Remove session metadata from Redis.

        Args:
            scope: The session owner.
        """
        info = self._session_info.get(scope)
        if info is None:
            return
        try:
            await coordination.release(scope, info.session_id)
        except BrowserCoordinationUnavailable as exc:
            self._coordination_failed(exc)


async def _open_browser(playwright: Playwright) -> Browser:
    """The browser service's Chromium when the deployment has one, else one of the worker's own.

    The service publishes its address in ``BROWSER_SERVER_ENDPOINT_FILE`` (ADR-059 (h)): it is
    read at every (re)connection, since a service that starts again publishes a new one.

    Args:
        playwright: The worker's started Playwright driver.

    Returns:
        The connected or launched browser.

    Raises:
        OSError: The service has published no address yet (it is starting).
    """
    endpoint_file = settings.browser_server_endpoint_file
    if not endpoint_file:
        # In the API container Chromium has no sandbox: no seccomp profile lets it build one.
        return await launch_chromium(
            playwright, executable=settings.browser_chromium_executable, sandbox=False, proxy=None
        )
    address = await asyncio.to_thread(Path(endpoint_file).read_text, encoding="utf-8")
    return await playwright.chromium.connect(
        address.strip(), timeout=settings.browser_action_timeout_seconds * 1000
    )
