"""
Browser session wrapper around a Playwright BrowserContext.

Provides high-level browser interaction methods (navigate, click, fill, find,
read) with security checks, page views built from Playwright's AI snapshot
(``page_view.py``), and resource limit enforcement.

Phase: evolution F7 — Browser Control (Playwright)
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterable
from contextlib import suppress
from functools import wraps
from typing import TYPE_CHECKING, Concatenate, Literal

import structlog

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.infrastructure.browser.act_gate import ActGate
from src.infrastructure.browser.bounds import action_timeout_ms, bounded
from src.infrastructure.browser.commitments import Commitment, CommitmentHeld
from src.infrastructure.browser.completion import run_to_completion, settle_navigation
from src.infrastructure.browser.consent import settle_consent
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.form_fields import (
    Cover,
    PlannedField,
    cover_of,
    fill_planned,
    options_named,
    read_field,
)
from src.infrastructure.browser.handover import SessionHandover
from src.infrastructure.browser.models import PageMatches, PageSnapshot, PageTab
from src.infrastructure.browser.page_text import main_text
from src.infrastructure.browser.page_view import find_matches, normalize_ref, render_view
from src.infrastructure.browser.screenshots import capture
from src.infrastructure.browser.security import BrowserSecurityPolicy, ContextNetworkGuard
from src.infrastructure.browser.sign_in import SessionSignIn, SignInAsked
from src.infrastructure.browser.stakes import Owner
from src.infrastructure.browser.view_memory import ViewMemory
from src.infrastructure.observability.log_facts import url_host
from src.infrastructure.observability.metrics_browser import (
    browser_actions_total,
    browser_navigation_duration_seconds,
    browser_pool_events_total,
    browser_snapshot_tokens,
)

if TYPE_CHECKING:
    from playwright.async_api import (
        BrowserContext,
        Dialog,
        Download,
        Frame,
        Locator,
        Page,
        Response,
    )

logger = structlog.get_logger(__name__)


#: The empty page a new tab starts on.
_BLANK_PAGE = "about:blank"
#: The keys that activate what has the focus: what the page then sends is the key's act.
_ACTIVATING_KEYS = frozenset({"Enter", "Space"})


def _while_active[**P, R](
    operation: Callable[Concatenate[BrowserSession, P], Awaitable[R]],
) -> Callable[Concatenate[BrowserSession, P], Awaitable[R]]:
    """Nested browser calls remain active through success, failure and cancellation.

    An operation that ends, however it ends, ends the act it ran: nothing the page sends
    afterwards answers to it.
    """

    @wraps(operation)
    async def run(session: BrowserSession, *args: P.args, **kwargs: P.kwargs) -> R:
        session._active_operations += 1
        try:
            return await operation(session, *args, **kwargs)
        finally:
            session._active_operations -= 1
            session.last_activity = time.monotonic()
            if not session._active_operations:
                session._guard.act_over()

    return run


class BrowserSession(SessionHandover, ActGate, SessionSignIn):
    """Manages one conversation runtime's browser session within a BrowserContext.

    Each session wraps a Playwright BrowserContext and provides high-level
    browser interaction methods (navigate, click, fill, find, read) with security
    checks and page views the agent acts on by reference.

    Args:
        scope: The account and runtime that own the session.
        context: The Playwright BrowserContext for this session.
        security: Security policy for URL validation and input sanitization.
        guard: The context's network guard, which says when it refused a document.
    """

    def __init__(
        self,
        scope: BrowserScope,
        context: BrowserContext,
        security: BrowserSecurityPolicy,
        guard: ContextNetworkGuard,
    ) -> None:
        self.scope = scope
        self.user_id = str(scope.owner_id)
        self.context = context
        self.page: Page | None = None
        self.created_at = time.monotonic()
        self.last_activity = time.monotonic()
        self.last_screenshot_at = 0.0
        self.navigation_count = 0
        #: Set when the task's lease was lost: every later action refuses (pool.leased).
        self.lost = False
        #: Set when the context closed under it: the pool recycles it (ADR-059 (i)).
        self.context_lost = False
        context.on("close", self._on_context_closed)
        #: The acts this task held for the person's confirmation (ref; None: the focused field).
        self.commitments: list[tuple[str | None, Commitment]] = []
        #: The request under which this task handed its page to the person, None when it
        #: handed none (ADR-403): the task hands it up as it ends, and acts no more meanwhile.
        self.handed_over: str | None = None
        #: The sign-in it asked LIA to make with a login the person kept (ADR-419), None when
        #: it asked none: handed up as the task ends, and the page acted on no more meanwhile.
        self.sign_in_asked: SignInAsked | None = None
        #: Until when an act it handed up waits for its person (monotonic; 0: none).
        self.awaiting_until = 0.0
        #: The run whose task handed that act up: no other task of it starts meanwhile.
        self.awaiting_run: str | None = None
        self._active_operations = 0
        self._security = security
        self._guard = guard
        #: The frame the last act worked in: a dialog answered goes on with that act.
        self._acted_in: Frame | None = None
        self._download_refused = False
        self._dialog: Dialog | None = None
        self._dialog_opened = asyncio.Event()
        self._last_title = ""
        #: Open tabs, in the order they opened; ``page`` is the current one.
        self._tabs: list[Page] = []
        self._opened_tab: Page | None = None
        self._views = ViewMemory()
        self._view_budget = settings.browser_ax_tree_max_tokens
        self._popup_handler_registered = False
        #: Held by a browser task for its whole run: two tasks never drive the page at once.
        self.task_lock = asyncio.Lock()
        #: Held by one page action at a time: calls a model makes side by side run in turn.
        self.action_lock = asyncio.Lock()

    @property
    def is_busy(self) -> bool:
        """Idle cleanup cannot retire an operation still awaiting Playwright."""
        return self._active_operations > 0

    def _register_popup_handler(self) -> None:
        """Hear the tabs the pages open (once per context)."""
        if not self._popup_handler_registered:
            self.context.on("page", self._handle_new_page)
            self._popup_handler_registered = True

    def _watch(self, page: Page) -> None:
        """Hear what a tab does; ``SessionHandover.detach`` removes each of these."""
        page.on("download", self._on_download)
        page.on("dialog", self._on_dialog)
        page.on("close", self._on_tab_closed)
        page.on("crash", self._on_crash)
        self._tabs.append(page)

    def begin_task(
        self,
        view_budget_tokens: int,
        owner: Owner | None = None,
        private_addresses: Iterable[str] = (),
    ) -> None:
        """A new task: its model read no view yet, and its context window bounds every view.

        Args:
            view_budget_tokens: The tokens one view may take in this task's model context.
            owner: What the account states of the person the task serves (``stakes.Owner``).
            private_addresses: The keys (``stakes.address_key``) of the task's addresses that
                came from the person's own records: going there acts under their account.
        """
        self._views.forget()
        self._view_budget = view_budget_tokens
        self.commitments = []
        self.handed_over = None
        self.sign_in_asked = None
        self._guard.posts.stakes.serve(owner or Owner(), private_addresses)

    def _on_crash(self, page: Page) -> None:
        """A tab whose renderer crashed leaves the tabs: the next navigation opens a new one."""
        logger.warning("browser_page_crashed")
        browser_pool_events_total.labels(event="page_crashed").inc()
        self._on_tab_closed(page)

    def _on_tab_closed(self, page: Page) -> None:
        """A closed tab leaves the list; the last one left becomes current if it was."""
        self._views.forget(page)
        if page in self._tabs:
            self._tabs.remove(page)
        if page is self.page:
            self.page = self._tabs[-1] if self._tabs else None

    async def _on_dialog(self, dialog: Dialog) -> None:
        """Hold a dialog the page opened until the agent answers it (Playwright dismisses unheld ones).

        ``beforeunload`` is accepted at once: leaving a page is the agent's own act.
        """
        if dialog.type == "beforeunload":
            await dialog.accept()
            return
        self._dialog = dialog
        self._dialog_opened.set()
        logger.info("browser_dialog_held", dialog_type=dialog.type)

    def _on_download(self, download: Download) -> None:
        """Remember a download the page started; the context refuses it (no file written)."""
        self._download_refused = True
        logger.info("browser_download_refused", url_host=url_host(download.url))

    def _refusal_of(self, page: Page) -> BrowserRefusalReason | None:
        """What the browser refused on ``page`` since the action began, if anything.

        Both facts are consumed: the next action starts from a clean slate.
        """
        refused = self._guard.take_refusal(page)
        downloaded, self._download_refused = self._download_refused, False
        if refused is not None:
            return refused
        return BrowserRefusalReason.DOWNLOAD_REFUSED if downloaded else None

    def _before_action(self, page: Page) -> None:
        """Forget what a page did between two actions: each action answers for its own."""
        self._refuse_while_held()
        self._refusal_of(page)
        self._guard.take_unborn_refusal()
        self._guard.posts.take_held()
        self._opened_tab = None

    async def _after_action(
        self, page: Page, replay: tuple[str | None, bool] | None = None
    ) -> Page:
        """Say what an action led to before anything reads the page.

        Args:
            page: The page the action worked on.
            replay: How the act can be replayed once confirmed — the control it clicked,
                or the field it pressed Enter in (None: the focused one), and whether it
                was Enter. None for an act that cannot be.

        Returns:
            The page to read: the tab the action opened, once loaded, else ``page``.

        Raises:
            BrowserRefusal: The action's navigation was refused, it started a
                download, the tab it opened was refused, the page now stands on a
                non-public address, or it posted a form no act can replay.
            CommitmentHeld: It posted a form without a permit: held for the person.
        """
        self._guard.act_over()
        refusal = self._refusal_of(page)
        if refusal is not None:
            raise BrowserRefusal(refusal)
        held = self._guard.posts.take_held()
        if held is not None:
            if replay is None:
                raise BrowserRefusal(BrowserRefusalReason.FORM_POST_REFUSED)
            raise CommitmentHeld(
                replay[0], await self.reread(replay[0], enter=replay[1], held=held)
            )
        page = await self._follow_opened_tab(page)
        await self._guard.ensure_public(page.url)
        return page

    async def _follow_opened_tab(self, page: Page) -> Page:
        """The tab an action opened becomes the current one once loaded; a refused one closes."""
        opened, self._opened_tab = self._opened_tab, None
        if opened is None or opened.is_closed():
            return page
        refused = self._guard.take_unborn_refusal()
        if refused is not None:
            await opened.close()
            raise BrowserRefusal(refused)
        await settle_navigation(opened)
        self.page = opened
        return opened

    async def _handle_new_page(self, new_page: Page) -> None:
        """Adopt a tab a page opened during an action of the agent or the person's; close any other.

        A tab opened by a page's own timer between two actions is nobody's request (an
        advertisement, most of the time). While the person drives (ADR-403), a tab is theirs:
        a sign-in window, most of the time. The pages the session opens itself have no opener.

        Args:
            new_page: The newly opened page (popup or tab).
        """
        if new_page in self._tabs or await new_page.opener() is None:
            return
        if not (self.is_busy or self.posts.person_drives):
            logger.info("browser_popup_closed", url_host=url_host(new_page.url))
            await new_page.close()
            return
        self._watch(new_page)
        self._opened_tab = new_page
        logger.info("browser_tab_opened", url_host=url_host(new_page.url), tabs=len(self._tabs))

    @_while_active
    async def navigate(self, url: str) -> PageSnapshot:
        """Navigate to a URL the security policy allows; the context's guard judges the rest.

        Args:
            url: The URL to navigate to.

        Returns:
            The page's lean view, its references ready to act on.

        Raises:
            BrowserRefusal: The navigation cap is reached, the URL or a hop of its
                redirects is refused, it serves a file, or the loaded page was sent
                on to a refused address.
            PlaywrightError: The page failed to load (the page is then discarded).
            TimeoutError: The page stopped answering (a frozen renderer).
        """
        self._check_limits()
        if self._dialog is not None:
            raise BrowserRefusal(BrowserRefusalReason.DIALOG_PENDING)

        # SSRF validation
        is_valid, _ = await self._security.validate_navigation_url(url)
        if not is_valid:
            raise BrowserRefusal(BrowserRefusalReason.BLOCKED_URL)

        # Create or reuse page (the context's network guard covers it already)
        if self.page is None or self.page.is_closed():
            self.page = await self.context.new_page()
            self._watch(self.page)
            self._register_popup_handler()
        page = self.page
        self._before_action(page)

        # Navigate with duration tracking
        timeout_ms = settings.browser_page_load_timeout_seconds * 1000
        nav_start = time.monotonic()
        response: Response | None = None
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            # Scripts render after the document: load, then a quiet network, both bounded
            # (a page that never goes quiet — a long poll, a beacon — is read at the cap).
            await settle_navigation(page)
            await settle_consent(page)
        except Exception as nav_error:
            refusal = self._refusal_of(page)
            if refusal is not None:
                # The guard refused the document, or it was a download: the page is
                # sound, only this destination is not allowed.
                raise BrowserRefusal(refusal) from nav_error
            # Page crashed or navigation failed — close corrupted page to prevent
            # subsequent operations from hanging on a dead page
            # Best-effort cleanup: page may already be crashed
            with suppress(Exception):
                if not page.is_closed():
                    await page.close()
            self.page = None
            raise nav_error
        # A script may have sent the page on to a refused address after it loaded.
        page = await self._after_action(page)
        if self._guard.posts.stakes.is_private(url):
            # The address came from one of the person's own records: it may carry their
            # authority (a link to confirm, to unsubscribe), and so does where it led.
            await self.grant_account(url)
            await self.grant_account(page.url)

        browser_navigation_duration_seconds.observe(time.monotonic() - nav_start)
        browser_actions_total.labels(action_type="navigate", status="success").inc()

        self.navigation_count += 1
        self.last_activity = time.monotonic()

        failed = response is not None and not response.ok
        return await self._view(page, status=response.status if failed and response else None)

    @_while_active
    async def snapshot(self, target: str | None = None, depth: int | None = None) -> PageSnapshot:
        """The page as the agent acts on it: its lean view, or one element unfolded whole.

        Args:
            target: A reference to unfold whole, its addresses and every item included;
                None for the page's lean view.
            depth: How many levels below the page or the target to show; None for all.

        Returns:
            The view within the token budget, what the budget hid counted.

        Raises:
            BrowserRefusal: No page is open, or ``target`` names no element of it.
            TimeoutError: The page stopped answering (a frozen renderer).
        """
        page = self._open_page()
        self.last_activity = time.monotonic()
        return await self._view(page, target=target, depth=depth)

    @_while_active
    async def find(self, text: str, max_results: int) -> PageMatches:
        """The elements and texts of the whole page that ``text`` names, folded lists included.

        Args:
            text: The words to look for (case is ignored).
            max_results: The most matches to return; the total is always counted.

        Returns:
            The matches in page order, each with its reference or the nearest one around it.

        Raises:
            BrowserRefusal: No page is open.
            TimeoutError: The page stopped answering (a frozen renderer).
        """
        page = self._open_page()
        self.last_activity = time.monotonic()
        snapshot = await page.aria_snapshot(mode="ai", timeout=action_timeout_ms())
        matches = await asyncio.to_thread(find_matches, snapshot, text)
        return PageMatches(
            url=page.url,
            title=await self._title(page),
            matches=matches[:max_results],
            total=len(matches),
        )

    @_while_active
    async def read_text(self, target: str | None = None) -> PageSnapshot:
        """The text a person reads on the page, or in one element of it, whole.

        Args:
            target: A reference whose text to read; None for the page's main content.

        Returns:
            The text, uncut: the caller reads it by windows.

        Raises:
            BrowserRefusal: No page is open, or ``target`` names no element of it.
            TimeoutError: The page stopped answering (a frozen renderer).
        """
        page = self._open_page()
        self.last_activity = time.monotonic()
        if target is None:
            text = await main_text(page)
        else:
            locator = await self._ref_locator(page, target)
            text = await locator.inner_text(timeout=action_timeout_ms())
        return PageSnapshot(url=page.url, title=await self._title(page), content=text)

    @_while_active
    async def click(self, ref: str, *, confirmed: bool = False) -> PageSnapshot:
        """Click the element a reference names.

        Args:
            ref: Element reference (e.g., 'e12').
            confirmed: Whether the click is the act the person confirmed: what it sends
                then leaves as theirs.

        Returns:
            The page's lean view after the click.

        Raises:
            BrowserRefusal: No page is open, the reference names no element of it, or
                what the click led to was refused.
        """
        page = self._open_page()
        locator, through_label = await self._uncovered(page, ref)

        self._before_action(page)
        await self._begin_act(page, locator, confirmed=confirmed)
        await run_to_completion(
            page,
            lambda: locator.click(timeout=action_timeout_ms(), force=through_label),
            interrupt=self._dialog_opened,
        )
        browser_actions_total.labels(action_type="click", status="success").inc()
        self.last_activity = time.monotonic()

        page = await self._after_action(page, replay=(ref, False))
        return await self._view(page, changes=True)

    @_while_active
    async def fill(self, ref: str, value: str, *, slowly: bool = False) -> PageSnapshot:
        """Fill the form field a reference names with a sanitized value.

        Args:
            ref: Element reference (e.g., 'e12').
            value: The value to fill into the field.
            slowly: Type it key by key, for fields that react to each key (suggestions).

        Returns:
            The page's lean view after the input.

        Raises:
            BrowserRefusal: No page is open, the reference names no element of it, the
                field takes a secret, the value is a payment card's number, or what the
                input led to was refused.
        """
        page = self._open_page()
        safe_value = self._security.sanitize_fill_value(value)
        locator = await self._ref_locator(page, ref)
        self._typing(await read_field(locator), safe_value, page.url)

        async def type_in() -> None:
            if slowly:
                await locator.press_sequentially(safe_value, timeout=action_timeout_ms())
            else:
                await locator.fill(safe_value, timeout=action_timeout_ms())

        self._before_action(page)
        await run_to_completion(page, type_in, interrupt=self._dialog_opened)
        browser_actions_total.labels(action_type="fill", status="success").inc()
        self.last_activity = time.monotonic()

        page = await self._after_action(page)
        return await self._view(page, changes=True)

    @_while_active
    async def select_option(self, ref: str, labels: list[str]) -> PageSnapshot:
        """Choose options of a list (a ``<select>``) by their labels.

        Args:
            ref: Reference of the list.
            labels: The labels of the options to choose, as the view shows them.

        Returns:
            The page's lean view after the choice.

        Raises:
            BrowserRefusal: No page is open, the reference names no element of it, the
                element is no list of options, or one label names none of its options.
        """
        page = self._open_page()
        locator = await self._ref_locator(page, ref)
        chosen = await options_named(locator, labels)

        self._before_action(page)
        await run_to_completion(
            page,
            lambda: locator.select_option(label=chosen, timeout=action_timeout_ms()),
            interrupt=self._dialog_opened,
        )
        browser_actions_total.labels(action_type="select_option", status="success").inc()
        self.last_activity = time.monotonic()

        page = await self._after_action(page)
        return await self._view(page, changes=True)

    @_while_active
    async def fill_form(self, fields: list[tuple[str, str]]) -> PageSnapshot:
        """Fill several fields at once: text typed, lists chosen, boxes checked.

        Every field is checked before the first is touched: a secret field, a payment
        card's number or a missing element refuses the whole form, never half of it.

        Args:
            fields: ``(reference, value)`` pairs; a box takes « true » or « false », a list
                the label of its option.

        Returns:
            The page's lean view once every field is filled.

        Raises:
            BrowserRefusal: No page is open, a reference names no element, a field takes
                a secret, a list has no such option, or what the input led to was refused.
        """
        page = self._open_page()
        plan: list[PlannedField] = []
        for ref, value in fields:
            locator = await self._ref_locator(page, ref)
            field = await read_field(locator)
            kind, safe = field.kind, self._security.sanitize_fill_value(value)
            self._typing(field, safe, page.url)
            if kind == "list":
                plan.append(PlannedField(locator, kind, await options_named(locator, [safe])))
            elif kind == "check":
                _, through_label = await self._uncovered(page, ref)
                plan.append(PlannedField(locator, kind, safe, through_label))
            else:
                plan.append(PlannedField(locator, kind, safe))

        self._before_action(page)
        await run_to_completion(page, lambda: fill_planned(plan), interrupt=self._dialog_opened)
        browser_actions_total.labels(action_type="fill_form", status="success").inc()
        self.last_activity = time.monotonic()

        page = await self._after_action(page)
        return await self._view(page, changes=True)

    @_while_active
    async def press_key(self, key: str, *, confirmed: bool = False) -> PageSnapshot:
        """Press a validated keyboard key.

        Args:
            key: The key to press (e.g., 'Enter', 'Tab').
            confirmed: Whether the key is the act the person confirmed.

        Returns:
            The page's lean view after the key press.

        Raises:
            BrowserRefusal: No page is open, the key is not allowed, or what the key
                led to was refused.
        """
        page = self._open_page()
        if not self._security.validate_key(key):
            raise BrowserRefusal(BrowserRefusalReason.BLOCKED_KEY)

        self._before_action(page)
        if key in _ACTIVATING_KEYS:
            focused = await self._act_target(page, None)
            await self._begin_act(page, focused, confirmed=confirmed)
        await run_to_completion(
            page,
            lambda: bounded(page.keyboard.press(key)),
            interrupt=self._dialog_opened,
        )
        browser_actions_total.labels(action_type="press_key", status="success").inc()
        self.last_activity = time.monotonic()

        page = await self._after_action(page, replay=(None, True) if key == "Enter" else None)
        return await self._view(page, changes=True)

    @_while_active
    async def go_back(self) -> PageSnapshot:
        """Go back to the tab's previous page.

        Returns:
            The previous page's lean view.

        Raises:
            BrowserRefusal: No page is open, the navigation cap is reached, the tab has no
                previous page, or the page it leads to is refused.
        """
        page = self._open_page()
        self._check_limits()
        before = page.url
        self._before_action(page)
        await run_to_completion(
            page,
            lambda: page.go_back(timeout=settings.browser_page_load_timeout_seconds * 1000),
            interrupt=self._dialog_opened,
        )
        if page.url == before:
            raise BrowserRefusal(BrowserRefusalReason.NO_HISTORY)
        if page.url == _BLANK_PAGE:
            # The tab's initial empty page is no page the person visited: back where it was.
            await run_to_completion(
                page,
                lambda: page.go_forward(timeout=settings.browser_page_load_timeout_seconds * 1000),
            )
            raise BrowserRefusal(BrowserRefusalReason.NO_HISTORY)
        self.navigation_count += 1
        browser_actions_total.labels(action_type="go_back", status="success").inc()
        self.last_activity = time.monotonic()
        page = await self._after_action(page)
        return await self._view(page)

    @_while_active
    async def hover(self, ref: str) -> PageSnapshot:
        """Rest the pointer on an element: menus and tooltips that open on hover open.

        Raises:
            BrowserRefusal: No page is open, the reference names no element, another
                element covers it, or what the hover led to was refused.
        """
        page = self._open_page()
        locator, _ = await self._uncovered(page, ref)
        self._before_action(page)
        await run_to_completion(
            page,
            lambda: locator.hover(timeout=action_timeout_ms()),
            interrupt=self._dialog_opened,
        )
        browser_actions_total.labels(action_type="hover", status="success").inc()
        self.last_activity = time.monotonic()
        page = await self._after_action(page)
        return await self._view(page, changes=True)

    @_while_active
    async def drag(self, source_ref: str, target_ref: str) -> PageSnapshot:
        """Drag one element onto another (a card to a column, a handle along a slider).

        Raises:
            BrowserRefusal: No page is open, a reference names no element, the dragged
                element is covered, or what the drop led to was refused.
        """
        page = self._open_page()
        source, _ = await self._uncovered(page, source_ref)
        target = await self._ref_locator(page, target_ref)
        self._before_action(page)
        await run_to_completion(
            page,
            lambda: source.drag_to(target, timeout=action_timeout_ms()),
            interrupt=self._dialog_opened,
        )
        browser_actions_total.labels(action_type="drag", status="success").inc()
        self.last_activity = time.monotonic()
        page = await self._after_action(page)
        return await self._view(page, changes=True)

    @_while_active
    async def wait_for(
        self, text: str | None = None, text_gone: str | None = None, seconds: float | None = None
    ) -> PageSnapshot:
        """Wait until a text shows, or a text is gone, or a time has passed; then observe.

        Every wait is bounded by ``BROWSER_PAGE_LOAD_TIMEOUT_SECONDS``: the view says
        whether what was awaited happened within it.

        Args:
            text: Wait until this text is visible.
            text_gone: Wait until this text is no longer visible.
            seconds: Wait this long (bounded).

        Returns:
            The page's lean view, ``waited_for_met`` saying whether the wait was met.

        Raises:
            BrowserRefusal: No page is open, or a dialog blocks it.
        """
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError

        page = self._open_page()
        bound = float(settings.browser_page_load_timeout_seconds)
        met = True
        if seconds is not None:
            await asyncio.sleep(min(max(seconds, 0.0), bound))
        waits: tuple[tuple[str | None, Literal["visible", "hidden"]], ...] = (
            (text, "visible"),
            (text_gone, "hidden"),
        )
        for wanted, state in waits:
            if not wanted:
                continue
            try:
                await page.get_by_text(wanted).first.wait_for(state=state, timeout=bound * 1000)
            except PlaywrightTimeoutError:
                met = False
        self.last_activity = time.monotonic()
        view = await self._view(self._open_page(), changes=True)
        return view.model_copy(update={"waited_for_met": met})

    async def where(self) -> tuple[str, str]:
        """Where the session stands: the current page's address and title ("" without a page).

        A page that stops answering, or a dialog that blocks it, gives the last title read:
        a task's report never waits on it.
        """
        from playwright.async_api import Error as PlaywrightError

        page = self.page
        if page is None or page.is_closed():
            return "", ""
        if self._dialog is None:
            # The title is a courtesy of the report: an unanswering page keeps the last one.
            with suppress(TimeoutError, PlaywrightError):
                self._last_title = await self._title(page)
        return page.url, self._last_title

    @_while_active
    async def list_tabs(self) -> list[PageTab]:
        """The open tabs, in the order they opened.

        Raises:
            BrowserRefusal: No page is open, or a dialog blocks it.
        """
        self._open_page()
        return [
            PageTab(
                index=index,
                title=await self._title(tab),
                url=tab.url,
                current=tab is self.page,
            )
            for index, tab in enumerate(self._tabs)
        ]

    @_while_active
    async def select_tab(self, index: int | None) -> PageSnapshot:
        """Make a tab the current one; the agent's actions go to it from now on.

        Raises:
            BrowserRefusal: No page is open, a dialog blocks it, or no tab has ``index``.
        """
        self._open_page()
        self._refuse_while_held()
        tab = self._tab_at(index)
        self.page = tab
        await bounded(tab.bring_to_front())
        return await self._view(tab)

    @_while_active
    async def close_tab(self, index: int | None) -> PageSnapshot:
        """Close a tab; when it was the current one, the last tab left becomes current.

        Raises:
            BrowserRefusal: No page is open, a dialog blocks it, no tab has ``index``, or no
                tab is left.
        """
        self._open_page()
        self._refuse_while_held()
        await bounded(self._tab_at(index).close())
        return await self._view(self._open_page())

    @_while_active
    async def handle_dialog(self, accept: bool, prompt_text: str | None = None) -> PageSnapshot:
        """Answer the dialog that blocks the page.

        Args:
            accept: True to accept (OK), False to dismiss (Cancel).
            prompt_text: The text a ``prompt`` dialog asks for, when accepting one.

        Returns:
            The page's lean view once the page went on.

        Raises:
            BrowserRefusal: No page is open, or no dialog waits for an answer.
        """
        if self.page is None or self.page.is_closed():
            raise BrowserRefusal(BrowserRefusalReason.NO_PAGE)
        dialog = self._dialog
        if dialog is None:
            raise BrowserRefusal(BrowserRefusalReason.NO_DIALOG)
        page = self.page
        self._dialog = None
        self._dialog_opened.clear()
        self._before_action(page)
        # The page goes on with the act that opened the dialog: what it sends now is that act's.
        await self._begin_act(page, None)

        async def answer() -> None:
            if not accept:
                await dialog.dismiss()
            elif prompt_text is None:
                await dialog.accept()
            else:
                await dialog.accept(self._security.sanitize_fill_value(prompt_text))

        await run_to_completion(page, answer, interrupt=self._dialog_opened)
        browser_actions_total.labels(action_type="handle_dialog", status="success").inc()
        self.last_activity = time.monotonic()
        page = await self._after_action(page)
        return await self._view(page, changes=True)

    @_while_active
    async def screenshot_with_thumbnail(self) -> tuple[bytes | None, bytes | None]:
        """The current page's screenshot and its overlay thumbnail; never raises.

        Returns:
            The full image and its thumbnail; both None when the page cannot be captured.
        """
        return await capture(self.page)

    async def close(self) -> None:
        """Close the page and browser context, releasing all resources."""
        try:
            if self.page and not self.page.is_closed():
                await self.page.close()
        except Exception as exc:
            # Context.close still owns the page after a page-specific failure.
            logger.warning("browser_page_close_failed", error_type=type(exc).__name__)
        try:
            await self.context.close()
        finally:
            self.page = None
        logger.info("browser_session_closed", user_id=self.user_id[:8])

    # ========================================================================
    # Private helpers
    # ========================================================================

    def _open_page(self) -> Page:
        """The page the agent works on, free to act on.

        Raises:
            BrowserRefusal: ``NO_PAGE`` when none is open; ``DIALOG_PENDING`` while a dialog
                blocks it (any call on the page would wait out its bound).
        """
        if self.page is None or self.page.is_closed():
            raise BrowserRefusal(BrowserRefusalReason.NO_PAGE)
        if self._dialog is not None:
            raise BrowserRefusal(BrowserRefusalReason.DIALOG_PENDING)
        return self.page

    async def _ref_locator(self, page: Page, raw_ref: str) -> Locator:
        """The element a reference names on the current page, checked before any action.

        Playwright would wait out the action timeout on a reference that names nothing; a
        reference read on a page left behind names a frame Playwright rejects. Both are said
        at once.

        Raises:
            BrowserRefusal: ``MALFORMED_REF`` when ``raw_ref`` is no reference;
                ``MISSING_ELEMENT`` when no element of the current page has it.
        """
        from playwright.async_api import Error as PlaywrightError

        ref = normalize_ref(raw_ref)
        if ref is None:
            raise BrowserRefusal(BrowserRefusalReason.MALFORMED_REF)
        locator = page.locator(f"aria-ref={ref}")
        try:
            found = await bounded(locator.count())
        except PlaywrightError:
            if page.is_closed():
                raise BrowserRefusal(BrowserRefusalReason.NO_PAGE) from None
            found = 0
        if found == 0:
            raise BrowserRefusal(BrowserRefusalReason.MISSING_ELEMENT)
        return locator

    async def _uncovered(self, page: Page, ref: str) -> tuple[Locator, bool]:
        """The element a reference names, refused at once when another element covers it.

        Playwright would retry a covered element until the action timeout, then fail
        without saying why.

        Returns:
            The element, and whether a click must go through its own label (a styled
            control drawn over it): Playwright's hit check refuses that click, a person's lands.
        """
        locator = await self._ref_locator(page, ref)
        cover = await cover_of(locator)
        if cover is Cover.OTHER:
            raise BrowserRefusal(BrowserRefusalReason.COVERED)
        return locator, cover is Cover.OWN_LABEL

    async def _title(self, page: Page) -> str:
        return await bounded(page.title())

    async def _view(
        self,
        page: Page,
        *,
        target: str | None = None,
        depth: int | None = None,
        status: int | None = None,
        changes: bool = False,
    ) -> PageSnapshot:
        """The page's lean view, or one element unfolded whole, within the token budget.

        A dialog the action opened blocks the page: the view is then the dialog itself.
        """
        if self._dialog is not None:
            return PageSnapshot(
                url=page.url,
                title=self._last_title,
                content="",
                dialog_kind=self._dialog.type,
                dialog_message=self._dialog.message,
                **self._tab_position(page),
            )
        source: Page | Locator = page if target is None else await self._ref_locator(page, target)
        snapshot = await source.aria_snapshot(mode="ai", depth=depth, timeout=action_timeout_ms())
        view = await asyncio.to_thread(
            render_view,
            snapshot,
            lean=target is None,
            budget_tokens=self._view_budget,
        )
        browser_snapshot_tokens.observe(view.tokens)
        self._last_title = await self._title(page)
        content, changes_only = view.text, False
        if target is None and depth is None:
            content, changes_only = await self._views.read(page, view.text, after_action=changes)
        return PageSnapshot(
            url=page.url,
            title=self._last_title,
            content=content,
            changes_only=changes_only,
            interactive_count=view.actionable,
            total_count=view.total_refs,
            hidden_lines=view.hidden_lines,
            status=status,
            **self._tab_position(page),
        )

    def _tab_position(self, page: Page) -> dict[str, int]:
        index = self._tabs.index(page) if page in self._tabs else 0
        return {"tab_index": index, "tab_count": max(len(self._tabs), 1)}

    def _tab_at(self, index: int | None) -> Page:
        if index is None or not 0 <= index < len(self._tabs):
            raise BrowserRefusal(BrowserRefusalReason.NO_TAB)
        return self._tabs[index]

    def _check_limits(self) -> None:
        """Check session resource limits before navigation.

        Raises:
            ValueError: If max navigations exceeded.
        """
        if self.navigation_count >= settings.browser_max_navigations_per_session:
            raise BrowserRefusal(BrowserRefusalReason.NAVIGATION_LIMIT)
