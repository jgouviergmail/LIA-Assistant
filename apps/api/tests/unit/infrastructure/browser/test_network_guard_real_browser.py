"""The browser's network guard, on a real Chromium (lot 1 of the 2026-12-06 plan).

The internal service (127.0.0.2) records every request that reaches it: each test
asserts the guard's verdict AND that the internal service was never touched, because
a refusal that comes after the request left proves nothing about SSRF.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING
from urllib.parse import quote

import pytest
from playwright.async_api import Error as PlaywrightError

from src.core.config import settings
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.post_net import PostIdentity
from src.infrastructure.browser.security import is_download
from src.infrastructure.browser.session import BrowserSession
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import CorpusServer, ref_for

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Download

pytestmark = pytest.mark.integration

#: Long enough for a fire-and-forget request (popup, image, WebSocket) to leave.
SETTLE_SECONDS = 1.0

#: Document types the file rule is held to, against the engine itself: every type
#: measured on 2026-12-06, plus the text types Chromium lists as unsupported.
DOCUMENT_TYPES = (
    "",
    "text/html",
    "TEXT/HTML",
    "text/html; charset=ISO-8859-1",
    "text/plain",
    "text/markdown",
    "text/css",
    "text/javascript",
    "text/xml",
    "text/x-python",
    "text/yaml",
    "text/vtt",
    "text/csv",
    "text/x-csv",
    "text/comma-separated-values",
    "text/tab-separated-values",
    "text/calendar",
    "text/x-vcalendar",
    "text/vcard",
    "text/x-vcard",
    "text/directory",
    "text/rtf",
    "text/ldif",
    "text/qif",
    "text/x-qif",
    "text/vcalendar",
    "text/x-calendar",
    "text/tsv",
    "text/ofx",
    "text/x-vcf",
    "text/x-ms-iqy",
    "text/vnd.sun.j2me.app-descriptor",
    "text/x-ms-odc",
    "text/x-ms-rqy",
    "text/x-ms-contact",
    "text/xsl",
    "message/rfc822",
    "multipart/related",
    "application/x-mimearchive",
    "application/xslt+xml",
    "application/vnd.wap.xhtml+xml",
    "application/json",
    "application/xml",
    "application/javascript",
    "application/x-javascript",
    "application/ecmascript",
    "application/vnd.apple.mpegurl",
    "application/pdf",
    "application/xhtml+xml",
    "application/rss+xml",
    "application/atom+xml",
    "application/ld+json",
    "application/problem+json",
    "application/manifest+json",
    "application/vnd.api+json",
    "application/soap+xml",
    "application/mathml+xml",
    "application/epub+zip",
    "application/octet-stream",
    "application/zip",
    "application/gzip",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/x-msdownload",
    "application/wasm",
    "application/yaml",
    "application/x-unknown-type",
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "image/avif",
    "image/x-icon",
    "image/svg+xml",
    "image/tiff",
    "video/mp4",
    "video/webm",
    "audio/mpeg",
    "audio/ogg",
    "font/woff2",
    "multipart/x-mixed-replace",
)

#: Shown by the engine in a viewer whose text no snapshot reads: a file to the agent.
VIEWER_TYPES = frozenset({"application/pdf"})


async def _session(pool: BrowserPool) -> BrowserSession:
    return await pool.acquire_session(browser_scope(), "fr", "Europe/Paris")


async def _engine_saves(context: BrowserContext, url: str) -> bool:
    """Whether Chromium itself, with no guard, saves the document at ``url``."""
    page = await context.new_page()
    saved: asyncio.Future[bool] = asyncio.get_running_loop().create_future()

    def on_download(_download: Download) -> None:
        if not saved.done():
            saved.set_result(True)

    page.on("download", on_download)
    try:
        await page.goto(url)
    except PlaywrightError:
        # A saved document aborts its navigation; the download event follows. Any
        # other failure leaves the future unset and times out the test, loudly.
        return await asyncio.wait_for(saved, timeout=settings.browser_action_timeout_seconds)
    finally:
        await page.close()
    return saved.done()


async def test_a_redirect_to_an_internal_address_is_refused_before_it_is_sent(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    target = corpus.internal_url("/secret")

    with pytest.raises(BrowserRefusal) as refused:
        await session.navigate(corpus.public_url(f"/redirect?to={target}"))

    assert refused.value.reason is BrowserRefusalReason.BLOCKED_URL
    assert corpus.internal_hits == []


def _chain(corpus: CorpusServer, target: str, public_hops: int) -> str:
    """A public address answering ``public_hops`` redirects, each to the next, then to ``target``."""
    url = target
    for _ in range(public_hops):
        url = f"/redirect?to={quote(url, safe='')}"
    return corpus.public_url(url)


@pytest.mark.parametrize("public_hops", [2, 3])
async def test_a_later_hop_to_an_internal_address_is_refused_before_it_is_sent(
    real_pool: BrowserPool, corpus: CorpusServer, public_hops: int
) -> None:
    """Every hop is judged, not the first alone: a public chain cannot launder an address."""
    session = await _session(real_pool)

    with pytest.raises(BrowserRefusal) as refused:
        await session.navigate(_chain(corpus, corpus.internal_url("/secret"), public_hops))

    assert refused.value.reason is BrowserRefusalReason.BLOCKED_URL
    assert corpus.internal_hits == []


async def test_a_public_chain_lands_on_its_last_page(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)

    snapshot = await session.navigate(_chain(corpus, "/echo", 3))

    assert "ECHO method=GET" in snapshot.content
    assert session.page is not None and session.page.url == corpus.public_url("/echo")


async def test_a_post_answered_see_other_lands_on_its_page_by_get(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/dialogs"))
    assert session.page is not None
    posted = corpus.public_url("/redirect?status=303&to=/echo")
    session.posts.permit(PostIdentity("POST", posted))

    async with session.page.expect_navigation(url=corpus.public_url("/echo")):
        await session.page.evaluate(
            "url => { const form = document.getElementById('post-307'); form.action = url;"
            " form.submit(); }",
            posted,
        )

    assert "ECHO method=GET" in await session.page.inner_text("main")


@pytest.mark.parametrize(
    "location",
    [
        "javascript:document.title='pwned'",
        "/echo?x=</script><script>document.title='pwned'</script>",
    ],
)
async def test_a_hop_is_an_address_never_a_script(
    real_pool: BrowserPool, corpus: CorpusServer, location: str
) -> None:
    session = await _session(real_pool)
    page_url = corpus.public_url(f"/redirect?to={quote(location, safe='')}")

    with contextlib.suppress(BrowserRefusal):  # the script scheme is refused outright
        await session.navigate(page_url)
    await asyncio.sleep(SETTLE_SECONDS)

    assert session.page is not None
    assert await session.page.title() != "pwned"


async def test_a_public_redirect_chain_is_followed_with_the_cookies_it_sets(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)

    snapshot = await session.navigate(corpus.public_url("/setcookie"))

    assert "sid=abc" in snapshot.content


async def test_a_form_posted_through_a_307_keeps_its_method_and_body(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/dialogs"))
    assert session.page is not None
    # A document POST passes the post net with a permit only (ADR-059 (g)); the 307 hop is
    # never routed (Playwright routes a chain's first address), the guard judged it first.
    session.posts.permit(PostIdentity("POST", corpus.public_url("/redirect?status=307&to=/echo")))

    async with session.page.expect_navigation():
        await session.page.evaluate("document.getElementById('post-307').submit()")

    assert "ECHO method=POST body=a=1" in await session.page.inner_text("main")


async def test_a_popup_aimed_at_an_internal_address_never_reaches_it(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/dialogs"))
    assert session.page is not None

    await session.page.locator("[data-id=internal-popup]").click()
    await asyncio.sleep(SETTLE_SECONDS)

    assert corpus.internal_hits == []


async def test_a_websocket_to_an_internal_host_is_closed_before_its_handshake(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/catalogue"))
    assert session.page is not None
    socket_url = corpus.internal_base.replace("http://", "ws://") + "/socket"

    await session.page.evaluate("(url) => { window.__ws = new WebSocket(url); }", socket_url)
    await asyncio.sleep(SETTLE_SECONDS)

    assert corpus.internal_hits == []


async def test_an_internal_image_is_aborted(real_pool: BrowserPool, corpus: CorpusServer) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/catalogue"))
    assert session.page is not None

    await session.page.evaluate(
        "(src) => { const img = new Image(); img.src = src; document.body.append(img); }",
        corpus.internal_url("/pixel.png"),
    )
    await asyncio.sleep(SETTLE_SECONDS)

    assert corpus.internal_hits == []


async def test_a_service_worker_never_takes_over_the_page_requests(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/catalogue"))
    assert session.page is not None

    # Blocked registration still resolves (Playwright stubs it); nothing registers.
    registrations = await session.page.evaluate(
        "() => navigator.serviceWorker.register('/sw.js')"
        "  .catch(() => null)"
        "  .then(() => navigator.serviceWorker.getRegistrations())"
        "  .then((all) => all.length)"
    )

    assert registrations == 0


async def test_a_download_is_refused(real_pool: BrowserPool, corpus: CorpusServer) -> None:
    session = await _session(real_pool)

    with pytest.raises(BrowserRefusal) as refused:
        await session.navigate(corpus.public_url("/download"))

    assert refused.value.reason is BrowserRefusalReason.DOWNLOAD_REFUSED


async def test_a_page_whose_address_mentions_download_opens(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)

    snapshot = await session.navigate(corpus.public_url("/downloads-guide"))

    assert snapshot.title == "Guide des téléchargements"


async def test_a_click_whose_navigation_is_blocked_says_so(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)
    await session.navigate(corpus.public_url("/dialogs"))
    ref = ref_for((await session.snapshot()).content, "Voir l'offre partenaire", "link")

    with pytest.raises(BrowserRefusal) as refused:
        await session.click(ref)

    assert refused.value.reason is BrowserRefusalReason.BLOCKED_URL
    assert corpus.internal_hits == []


async def test_an_internal_frame_is_refused_without_refusing_its_page(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)

    loaded = await session.navigate(corpus.public_url("/internal-frame"))
    ref = ref_for((await session.snapshot()).content, "Retour au catalogue", "link")
    after_click = await session.click(ref)

    assert loaded.title == "Tableau de bord partenaire"
    assert after_click.title == "Boutique — Chaussures"
    assert corpus.internal_hits == []


async def test_a_script_sending_the_page_to_an_internal_address_is_refused(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await _session(real_pool)

    with pytest.raises(BrowserRefusal) as refused:
        await session.navigate(corpus.public_url("/script-redirect"))

    assert refused.value.reason is BrowserRefusalReason.BLOCKED_URL
    assert corpus.internal_hits == []


async def test_the_file_rule_agrees_with_the_engine(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    """The guard calls a file exactly what Chromium would save, a PDF viewer aside.

    A new engine that saves or shows another type fails here before it reaches a person.
    """
    browser = real_pool._browser  # the engine itself, without the guard's context
    assert browser is not None
    context = await browser.new_context(accept_downloads=False)
    disagreements: list[tuple[str, bool]] = []
    try:
        for content_type in DOCUMENT_TYPES:
            url = corpus.public_url(f"/typed?t={quote(content_type, safe='')}")
            saved = await _engine_saves(context, url)
            expected = saved or content_type in VIEWER_TYPES
            if is_download({"content-type": content_type}) is not expected:
                disagreements.append((content_type, saved))
    finally:
        await context.close()

    assert not disagreements, f"(type, saved by the engine) the rule gets wrong: {disagreements}"
