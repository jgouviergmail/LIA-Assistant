"""The person takes the wheel, on a real Chromium (ADR-403).

The live view shows the page as Chromium draws it and carries the person's own taps, words and
keys to it. A form they send is their act and passes the post net; once they let go, the net
is the agent's again. Nothing they type reaches a log line.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from structlog.testing import capture_logs

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.infrastructure.browser.commitments import CommitmentHeld
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.post_net import site_of
from src.infrastructure.browser.session import BrowserSession
from src.infrastructure.browser.takeover import (
    InvalidCommand,
    LiveView,
    cookies_from,
    restore_site_cookies,
    site_cookies,
)
from tests.helpers.browser_harness import CorpusServer, ref_for

pytestmark = pytest.mark.integration

#: Long enough for Chromium to draw a frame, or for a request to leave.
_WAIT_SECONDS = 10.0


async def _signin_page(pool: BrowserPool, corpus: CorpusServer) -> BrowserSession:
    session = await pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    await session.navigate(corpus.public_url("/login"))
    return session


async def _tap(live: LiveView, session: BrowserSession, data_id: str) -> None:
    """Tap the element where the person sees it: the middle of its first line.

    A link wrapped over two lines has a bounding box whose centre can lie on its neighbour.
    """
    page = session.page
    assert page is not None and page.viewport_size is not None
    spot = await page.locator(f"[data-id={data_id}]").evaluate(
        "e => { const r = e.getClientRects()[0]; return [r.x + r.width / 2, r.y + r.height / 2]; }"
    )
    size = page.viewport_size
    await live.run({"type": "tap", "x": spot[0] / size["width"], "y": spot[1] / size["height"]})


async def test_the_person_sees_the_page_and_signs_in_with_their_own_hands(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _signin_page(real_pool, corpus)

    with capture_logs() as logs:
        async with LiveView(session, max_width=1280) as live:
            frame = await asyncio.wait_for(live.next_frame(), _WAIT_SECONDS)
            await _tap(live, session, "user")
            await live.run({"type": "text", "text": "ada-lovelace-1815"})
            await live.run({"type": "key", "key": "Tab"})
            await live.run({"type": "text", "text": "s3cret-Pa55"})
            await live.run({"type": "key", "key": "Enter"})  # their act: the net lets it pass
            loop = asyncio.get_running_loop()
            deadline = loop.time() + _WAIT_SECONDS
            while "POST /echo?login" not in corpus.public_hits and loop.time() < deadline:
                await asyncio.sleep(0.1)

    assert frame.jpeg.startswith(b"\xff\xd8")  # a JPEG, as Chromium drew it
    assert (frame.width, frame.height) == (1280, 720)
    assert "POST /echo?login" in corpus.public_hits
    assert "s3cret-Pa55" not in repr(logs) and "ada-lovelace-1815" not in repr(logs)


async def test_a_dialog_the_page_opens_is_shown_and_answered_by_the_person(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _signin_page(real_pool, corpus)

    async with LiveView(session, max_width=1280) as live:
        await asyncio.wait_for(live.next_frame(), _WAIT_SECONDS)
        tapped = asyncio.create_task(_tap(live, session, "greet"))
        message = await asyncio.wait_for(live.next_dialog(), _WAIT_SECONDS)
        await live.run({"type": "dialog", "accept": True})
        await asyncio.wait_for(tapped, _WAIT_SECONDS)

    assert message == "Bonjour"


@pytest.mark.parametrize(
    "command",
    [
        {"type": "tap", "x": 1.5, "y": 0.5},
        {"type": "tap"},
        {"type": "key", "key": "F12"},
        {"type": "text", "text": "x" * 1001},
        {"type": "text", "text": ""},
        {"type": "scroll", "dy": 10**6},
        {"type": "fit", "width": "wide", "height": 600},
        {"type": "fit"},
        {"type": "drag"},
    ],
)
async def test_a_command_out_of_its_bounds_is_refused(
    real_pool: BrowserPool, corpus: CorpusServer, command: dict[str, object]
) -> None:
    session = await _signin_page(real_pool, corpus)

    async with LiveView(session, max_width=1280) as live:
        with pytest.raises(InvalidCommand):
            await live.run(command)


async def _frame_of_size(live: LiveView, width: int, height: int) -> None:
    """Wait for a frame drawn at ``width`` × ``height`` (one drawn before a fit may come first)."""
    frame = await asyncio.wait_for(live.next_frame(), _WAIT_SECONDS)
    while (frame.width, frame.height) != (width, height):
        frame = await asyncio.wait_for(live.next_frame(), _WAIT_SECONDS)


async def test_the_page_takes_the_persons_frame_while_they_drive_and_its_own_after(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A phone shows the page laid out for a phone: legible, its fields big enough to tap."""
    session = await _signin_page(real_pool, corpus)
    page = session.page
    assert page is not None
    own = page.viewport_size

    async with LiveView(session, max_width=1280) as live:
        await asyncio.wait_for(live.next_frame(), _WAIT_SECONDS)
        await live.run({"type": "fit", "width": 364, "height": 600})
        await _frame_of_size(live, 364, 600)
        laid_out = await page.evaluate("[innerWidth, innerHeight]")
        await _tap(live, session, "user")  # a tap maps onto the page as the person sees it
        await live.run({"type": "text", "text": "ada"})
        typed = await page.locator("[data-id=user]").input_value()

    assert laid_out == [364, 600]
    assert typed == "ada"
    assert page.viewport_size == own  # the agent goes on with the page as it left it


@pytest.mark.parametrize(
    ("asked", "laid_out"),
    [((100, 5000), (320, 1600)), ((5000, 100), (1280, 320))],
)
async def test_a_frame_out_of_bounds_is_fitted_within_them(
    real_pool: BrowserPool,
    corpus: CorpusServer,
    asked: tuple[int, int],
    laid_out: tuple[int, int],
) -> None:
    session = await _signin_page(real_pool, corpus)
    page = session.page
    assert page is not None

    async with LiveView(session, max_width=1280) as live:
        await live.run({"type": "fit", "width": asked[0], "height": asked[1]})
        size = page.viewport_size

    assert size == {"width": laid_out[0], "height": laid_out[1]}


async def test_a_tab_opened_while_the_person_drives_takes_their_frame_and_gets_its_own_back(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    await session.navigate(corpus.public_url("/dialogs"))

    fitted = {"width": 364, "height": 600}
    loop = asyncio.get_running_loop()
    async with LiveView(session, max_width=1280) as live:
        await asyncio.wait_for(live.next_frame(), _WAIT_SECONDS)
        await live.run({"type": "fit", **fitted})
        await _frame_of_size(live, 364, 600)
        await _tap(live, session, "new-tab")
        deadline = loop.time() + _WAIT_SECONDS
        while len(session.context.pages) < 2 and loop.time() < deadline:
            await asyncio.sleep(0.05)
        opened = session.context.pages[-1]
        while opened.viewport_size != fitted and loop.time() < deadline:
            await asyncio.sleep(0.05)  # the view follows the new tab once it has loaded
        during = opened.viewport_size

    assert "/popup-target" in opened.url
    assert during == fitted
    assert opened.viewport_size == {"width": 1280, "height": 720}
    assert session.page is opened  # the agent goes on with the page the person left it on


async def test_when_the_tab_they_drive_closes_the_view_shows_the_page_left_behind(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """A sign-in window closes itself once done: the person sees the page that opened it."""
    session = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    await session.navigate(corpus.public_url("/dialogs"))
    opener = session.page
    loop = asyncio.get_running_loop()

    async with LiveView(session, max_width=1280) as live:
        await asyncio.wait_for(live.next_frame(), _WAIT_SECONDS)
        await _tap(live, session, "new-tab")
        deadline = loop.time() + _WAIT_SECONDS
        while len(session.context.pages) < 2 and loop.time() < deadline:
            await asyncio.sleep(0.05)
        opened = session.context.pages[-1]
        while live._page is not opened and loop.time() < deadline:  # the view follows the tab
            await asyncio.sleep(0.05)
        followed = live._page is opened
        await opened.close()
        while live._page is not opener and loop.time() < deadline:  # and comes back
            await asyncio.sleep(0.05)
        tapped = asyncio.create_task(_tap(live, session, "notice"))  # it alerts: a held click
        message = await asyncio.wait_for(live.next_dialog(), _WAIT_SECONDS)
        await live.run({"type": "dialog", "accept": True})
        await asyncio.wait_for(tapped, _WAIT_SECONDS)

    assert followed
    assert message == "Stock épuisé"  # the person's tap acted on the page left behind
    assert session.page is opener


async def test_where_the_person_drives_the_context_acts_under_their_account_afterwards(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """They may have signed in on the page they took, and on any page they went to."""
    session = await _signin_page(real_pool, corpus)
    stakes = session.posts.stakes
    assert not stakes.under_account(corpus.public_url("/"))

    async with LiveView(session, max_width=1280) as live:
        page = session.page
        assert page is not None
        await page.evaluate(
            "(url) => { location.href = url; }", f"{corpus.widget_base}/booking-widget"
        )
        await page.wait_for_url("**/booking-widget")
        assert await live.run({"type": "done"}) == "done"

    assert stakes.under_account(corpus.public_url("/echo"))  # where they took the wheel
    assert stakes.under_account(f"{corpus.widget_base}/echo")  # where they went with it


async def test_once_the_person_lets_go_the_net_is_the_agents_again(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _signin_page(real_pool, corpus)
    async with LiveView(session, max_width=1280) as live:
        assert await live.run({"type": "done"}) == "done"

    view = await session.snapshot()
    await session.fill(ref_for(view.content, "Identifiant", "textbox"), "ada")
    with pytest.raises(CommitmentHeld):  # the agent's own act: held for the person again
        await session.click(ref_for(view.content, "Se connecter", "button"))
    assert "POST /echo?login" not in corpus.public_hits


async def test_a_sites_cookies_are_kept_apart_and_never_overwrite_a_fresher_one(
    real_pool: BrowserPool, corpus: CorpusServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "browser_max_concurrent_sessions", 2)  # two people's pages
    signed_in = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    await signed_in.navigate(corpus.public_url("/setcookie"))  # the site sets sid=abc
    site = site_of(corpus.public_url("/"))

    kept = await site_cookies(signed_in.context, site)

    assert [cookie["name"] for cookie in kept] == ["sid"]  # the scope mark is never one of them
    later = await real_pool.acquire_session(BrowserScope(uuid4(), uuid4()))
    assert await restore_site_cookies(later.context, site, kept) is True
    assert [c["value"] for c in await site_cookies(later.context, site)] == ["abc"]
    older = [{**kept[0], "value": "older"}]
    assert await restore_site_cookies(later.context, site, older) is False  # the site's own stays
    assert [c["value"] for c in await site_cookies(later.context, site)] == ["abc"]
    assert [c["name"] for c in cookies_from([*kept, {"name": 1}, "not a cookie"])] == ["sid"]
