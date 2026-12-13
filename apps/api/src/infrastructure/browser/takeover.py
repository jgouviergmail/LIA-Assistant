"""The person takes the wheel: a live view of the page, their own hands on it (ADR-403).

A sign-in or a human check belongs to the person, never to the agent. The page the task stopped
on is shown to them live — Chromium's own screencast (CDP ``Page.startScreencast``), JPEG frames —
and what they do on it reaches the page through Playwright's mouse and keyboard. What they type
is never logged, stored or shown to a model, and the view is never recorded: a frame lives in
this process for as long as it takes to send it.

While they drive, the post net is theirs: a form they send is their own act and passes (the
network guard still judges every address). When they let go, the net is the agent's again.

Commands are validated here, whatever the client sends: a tap or a scroll is a position within
the frame (0..1), a text is bounded, a key is one of the keys the agent may press, a dialog is
answered only when one waits.

While they drive, the page is laid out for the frame they see it in (``fit``): on a phone, the
page a phone gets, legible and with fields a finger can tap, instead of a desktop page shrunk.
Each page gets its own viewport back when they let go, so the agent goes on where it left off.
"""

from __future__ import annotations

import asyncio
import base64
import time
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import structlog

from src.core.constants import (
    BROWSER_SCOPE_MARK_DOMAIN,
    BROWSER_TAKEOVER_FRAME_QUALITY,
    BROWSER_TAKEOVER_SCROLL_MAX_PIXELS,
    BROWSER_TAKEOVER_TEXT_MAX_CHARS,
    BROWSER_TAKEOVER_VIEWPORT_MAX_HEIGHT,
    BROWSER_TAKEOVER_VIEWPORT_MIN_PIXELS,
)
from src.infrastructure.browser.post_net import site_of
from src.infrastructure.browser.security import BrowserSecurityPolicy

if TYPE_CHECKING:
    from playwright.async_api import (
        BrowserContext,
        CDPSession,
        Cookie,
        Dialog,
        Page,
        ViewportSize,
    )

    from src.infrastructure.browser.session import BrowserSession

logger = structlog.get_logger(__name__)

#: Frames waiting to be sent. Chromium draws the next one once the last is acknowledged, and
#: a frame is acknowledged when it is taken: a slow client slows the screencast, never piles up.
_FRAME_BACKLOG = 2

Ending = Literal["done", "cancelled"]


@dataclass(frozen=True)
class Frame:
    """One picture of the page, as Chromium drew it."""

    jpeg: bytes
    #: The viewport the frame shows, in CSS pixels: a tap at (x, y) in 0..1 lands at x·width.
    width: int
    height: int


class InvalidCommand(ValueError):
    """A command the live view does not run (unknown, out of bounds, or a key not allowed)."""


class LiveView:
    """One person's hands on one session's page, until they let go.

    Use as an async context: entering starts the screencast and gives the post net to the
    person; leaving stops it and gives the net back, whatever happened in between.
    """

    def __init__(self, session: BrowserSession, *, max_width: int) -> None:
        self._session = session
        self._max_width = max_width
        self._frames: asyncio.Queue[tuple[Frame, object]] = asyncio.Queue(maxsize=_FRAME_BACKLOG)
        self._cdp: CDPSession | None = None
        self._page: Page | None = None
        self._dialogs: asyncio.Queue[str] = asyncio.Queue()
        #: The person's frame, once they said it; each page laid out for it, with its own size.
        self._fit: ViewportSize | None = None
        self._own_sizes: dict[Page, ViewportSize] = {}
        #: Whatever changes the page shown (a new tab, a closed one, a frame, the end) holds it:
        #: a tab still loading when the person lets go stands down instead of being shown after.
        self._switching = asyncio.Lock()
        self._ended = False
        self.commands = 0

    async def __aenter__(self) -> LiveView:
        page = self._session.page
        if page is None or page.is_closed():
            raise InvalidCommand("no page to show")
        # Where the person drives they may sign in: the context acts under their account
        # there from now on (and wherever they go next: the guard marks each page). Marked
        # BEFORE the wheel is given: a mark that failed leaves the net the agent's.
        await self._session.grant_account(page.url)
        self._session.posts.give_wheel()
        self._session.context.on("page", self._on_new_page)
        async with self._switching:
            await self._show(page)
        return self

    async def __aexit__(self, *_exc: object) -> None:
        self._session.context.remove_listener("page", self._on_new_page)
        try:
            async with self._switching:  # a tab being shown is shown first, then let go
                self._ended = True
                shown = self._page
                await self._stop()
                await self._give_back_sizes()
                if shown is not None and not shown.is_closed() and not self._session.lost:
                    self._session.page = shown  # the agent goes on where the person left it
        finally:
            self._ended = True
            self._session.posts.take_wheel()

    @property
    def moved(self) -> bool:
        """The page moved to another worker (a handover): this view can act on it no more."""
        return self._session.lost

    async def next_frame(self) -> Frame:
        """The next picture of the page (waits for one); taking it asks Chromium for the next."""
        frame, session_id = await self._frames.get()
        cdp = self._cdp
        if cdp is not None:
            with suppress(Exception):  # a detached session acknowledges nothing: the view moved on
                await cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
        return frame

    async def next_dialog(self) -> str:
        """The message of the next dialog the page opened (waits for one)."""
        return await self._dialogs.get()

    async def run(self, command: Mapping[str, object]) -> Ending | None:
        """Run one command of the person's.

        Args:
            command: ``{"type": ...}`` as the client sent it.

        Returns:
            ``"done"`` or ``"cancelled"`` when the person lets go; None otherwise.

        Raises:
            InvalidCommand: The command is unknown or out of its bounds.
        """
        kind = command.get("type")
        if kind in ("done", "cancelled"):
            return "done" if kind == "done" else "cancelled"
        page = self._page
        if page is None or page.is_closed():
            raise InvalidCommand("no page to act on")
        act = self._acts.get(kind) if isinstance(kind, str) else None
        if act is None:
            raise InvalidCommand("unknown command")
        self.commands += 1
        self._session.last_activity = time.monotonic()
        await act(page, command)
        return None

    @property
    def _acts(self) -> dict[str, Callable[[Page, Mapping[str, object]], Awaitable[None]]]:
        """What each command does to the page (a decision table: one entry per command)."""
        return {
            "tap": self._tap,
            "scroll": self._scroll,
            "text": self._type,
            "key": self._press,
            "dialog": self._answer,
            "fit": self._fit_to,
        }

    @staticmethod
    async def _tap(page: Page, command: Mapping[str, object]) -> None:
        x, y = _position(command)
        size = page.viewport_size or {"width": 0, "height": 0}
        await page.mouse.click(x * size["width"], y * size["height"])

    @staticmethod
    async def _scroll(page: Page, command: Mapping[str, object]) -> None:
        dy = _bounded_int(command.get("dy"), BROWSER_TAKEOVER_SCROLL_MAX_PIXELS)
        await page.mouse.wheel(0, dy)

    @staticmethod
    async def _type(page: Page, command: Mapping[str, object]) -> None:
        await page.keyboard.insert_text(_text(command.get("text")))

    @staticmethod
    async def _press(page: Page, command: Mapping[str, object]) -> None:
        key = command.get("key")
        if not isinstance(key, str) or not BrowserSecurityPolicy.validate_key(key):
            raise InvalidCommand("key not allowed")
        await page.keyboard.press(key)

    async def _answer(self, _page: Page, command: Mapping[str, object]) -> None:
        await self._session.handle_dialog(command.get("accept") is True)

    async def _fit_to(self, _page: Page, command: Mapping[str, object]) -> None:
        fit = _viewport(command, max_width=self._max_width)
        async with self._switching:
            self._fit = fit
            page = self._page  # the page shown now: a tab may have come meanwhile
            if self._ended or page is None or page.is_closed():
                return
            await self._lay_out(page)
            await self._show(page)  # the screencast draws at the new size

    async def _lay_out(self, page: Page) -> None:
        """Lay ``page`` out for the person's frame, remembering the size it had."""
        fit, own = self._fit, page.viewport_size
        if fit is None or own is None:
            return  # no frame said yet, or a page without a viewport of its own
        self._own_sizes.setdefault(page, own)
        await page.set_viewport_size(fit)

    async def _give_back_sizes(self) -> None:
        """Every page laid out for the person gets its own size back."""
        own_sizes, self._own_sizes = self._own_sizes, {}
        for page, size in own_sizes.items():
            if not page.is_closed():
                with suppress(Exception):  # a page closing meanwhile needs nothing back
                    await page.set_viewport_size(size)

    async def _show(self, page: Page) -> None:
        """Start the screencast of ``page`` (the screencast follows the newest tab)."""
        await self._stop()
        while not self._frames.empty():  # what the previous screencast drew is stale now
            self._frames.get_nowait()
        self._page = page
        page.on("dialog", self._on_dialog)
        page.on("close", self._on_shown_closed)
        cdp = await self._session.context.new_cdp_session(page)
        cdp.on("Page.screencastFrame", self._on_frame)
        size = page.viewport_size or {"width": self._max_width, "height": self._max_width}
        await cdp.send(
            "Page.startScreencast",
            {
                "format": "jpeg",
                "quality": BROWSER_TAKEOVER_FRAME_QUALITY,
                "maxWidth": min(self._max_width, size["width"]),
                "maxHeight": size["height"],
            },
        )
        self._cdp = cdp

    async def _stop(self) -> None:
        cdp, self._cdp = self._cdp, None
        if self._page is not None:
            self._page.remove_listener("dialog", self._on_dialog)
            self._page.remove_listener("close", self._on_shown_closed)
        if cdp is not None:
            with suppress(Exception):  # the page may be gone already: nothing left to stop
                await cdp.send("Page.stopScreencast")
                await cdp.detach()

    def _on_frame(self, event: Mapping[str, object]) -> None:
        """Keep the newest frame for the client; it is acknowledged when taken."""
        page = self._page
        if page is None or self._cdp is None:
            return
        size = page.viewport_size or {"width": 0, "height": 0}
        data = event.get("data")
        frame = Frame(
            jpeg=base64.b64decode(data) if isinstance(data, str) else b"",
            width=size["width"],
            height=size["height"],
        )
        if self._frames.full():
            with suppress(asyncio.QueueEmpty):
                self._frames.get_nowait()
        self._frames.put_nowait((frame, event.get("sessionId")))

    def _on_dialog(self, dialog: Dialog) -> None:
        self._dialogs.put_nowait(dialog.message)

    async def _on_new_page(self, page: Page) -> None:
        """A tab the page opened (a sign-in window) is the one the person sees now."""
        with suppress(Exception):  # a tab closing while it loads is nothing to show
            await page.wait_for_load_state("domcontentloaded")
            async with self._switching:
                if self._ended or page.is_closed():
                    return  # they let go meanwhile: the tab is the session's, not the view's
                await self._lay_out(page)
                await self._show(page)

    async def _on_shown_closed(self, page: Page) -> None:
        """The tab they saw closed (a sign-in window, once done): show the page left behind."""
        async with self._switching:
            left = self._session.page
            if self._ended or page is not self._page or left is None or left.is_closed():
                return
            with suppress(Exception):  # nothing left to show: the next command says so
                await self._lay_out(left)
                await self._show(left)


def _position(command: Mapping[str, object]) -> tuple[float, float]:
    x, y = command.get("x"), command.get("y")
    if not isinstance(x, int | float) or not isinstance(y, int | float):
        raise InvalidCommand("a tap needs its position")
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise InvalidCommand("a tap lands within the frame")
    return float(x), float(y)


def _pixels(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise InvalidCommand("a frame is a width and a height in pixels")
    return value


def _viewport(command: Mapping[str, object], *, max_width: int) -> ViewportSize:
    """The person's frame, brought within the bounds a page is laid out in."""
    width, height = _pixels(command.get("width")), _pixels(command.get("height"))
    return {
        "width": min(max(width, BROWSER_TAKEOVER_VIEWPORT_MIN_PIXELS), max_width),
        "height": min(
            max(height, BROWSER_TAKEOVER_VIEWPORT_MIN_PIXELS), BROWSER_TAKEOVER_VIEWPORT_MAX_HEIGHT
        ),
    }


def _bounded_int(value: object, bound: int) -> int:
    if not isinstance(value, int) or abs(value) > bound:
        raise InvalidCommand("a scroll is a bounded number of pixels")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > BROWSER_TAKEOVER_TEXT_MAX_CHARS:
        raise InvalidCommand("a text is bounded")
    return value


#: The values a cookie's ``sameSite`` takes, as Playwright spells them.
_SAME_SITE: dict[str, Literal["Lax", "None", "Strict"]] = {
    "Lax": "Lax",
    "None": "None",
    "Strict": "Strict",
}


def _cookie_site(cookie: Cookie) -> str:
    """The site a cookie belongs to; empty for the scope mark (ADR-059 amendment (i))."""
    domain = cookie["domain"].lstrip(".")
    if not domain or domain == BROWSER_SCOPE_MARK_DOMAIN:
        return ""
    return site_of(f"http://{domain}/")


async def site_cookies(context: BrowserContext, site: str) -> list[Cookie]:
    """The cookies ``context`` holds for ``site`` (another site's, and the mark, never).

    Args:
        context: A session's browser context.
        site: A registrable domain (``post_net.site_of``).

    Returns:
        Its cookies, as Playwright reads them.
    """
    return [cookie for cookie in await context.cookies() if _cookie_site(cookie) == site]


async def restore_site_cookies(context: BrowserContext, site: str, cookies: list[Cookie]) -> bool:
    """Load a kept sign-in into ``context``, unless the site already set cookies there.

    A cookie the site set in this context is fresher than a kept one: it is never overwritten.

    Args:
        context: A session's browser context.
        site: The site the cookies are for.
        cookies: The kept cookies (only ``site``'s are loaded).

    Returns:
        Whether they were loaded.
    """
    if await site_cookies(context, site):
        return False
    mine = [cookie for cookie in cookies if _cookie_site(cookie) == site]
    if not mine:
        return False
    await context.add_cookies(mine)  # type: ignore[arg-type]  # Cookie ⊂ SetCookieParam
    return True


def cookies_from(raw: object) -> list[Cookie]:
    """The well-formed cookies of a decoded JSON list (anything else is left out).

    Args:
        raw: What ``json.loads`` read from a kept sign-in.

    Returns:
        Its cookies, each with every field Playwright needs.
    """
    if not isinstance(raw, list):
        return []
    return [cookie for item in raw if (cookie := _cookie(item)) is not None]


def _cookie(item: object) -> Cookie | None:
    if not isinstance(item, dict):
        return None
    name, value, domain, path = (item.get(key) for key in ("name", "value", "domain", "path"))
    expires, http_only, secure = item.get("expires"), item.get("httpOnly"), item.get("secure")
    same_site = _SAME_SITE.get(str(item.get("sameSite")))
    if not (
        isinstance(name, str)
        and isinstance(value, str)
        and isinstance(domain, str)
        and isinstance(path, str)
        and isinstance(expires, int | float)
        and isinstance(http_only, bool)
        and isinstance(secure, bool)
        and same_site is not None
    ):
        return None
    return {
        "name": name,
        "value": value,
        "domain": domain,
        "path": path,
        "expires": float(expires),
        "httpOnly": http_only,
        "secure": secure,
        "sameSite": same_site,
    }


__all__ = [
    "Ending",
    "Frame",
    "InvalidCommand",
    "LiveView",
    "cookies_from",
    "restore_site_cookies",
    "site_cookies",
]
