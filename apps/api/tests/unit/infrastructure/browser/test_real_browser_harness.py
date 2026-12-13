"""The real-browser harness itself: a real Chromium, the corpus, the verdict table.

Every later browser suite rests on these three facts; if one of them breaks, the
suites that build on it would prove nothing.
"""

from __future__ import annotations

import pytest

from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from src.infrastructure.browser.pool import BrowserPool
from tests.fixtures.browser_scope import browser_scope
from tests.helpers.browser_harness import CorpusServer

pytestmark = pytest.mark.integration


async def test_the_pool_drives_a_real_chromium_through_the_public_corpus(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await real_pool.acquire_session(browser_scope(), "fr", "Europe/Paris")

    snapshot = await session.navigate(corpus.public_url("/catalogue"))

    assert snapshot.title == "Boutique — Chaussures"
    assert "Chaussures" in snapshot.content
    assert "GET /catalogue" in corpus.public_hits
    assert corpus.internal_hits == []


async def test_the_verdict_table_refuses_the_internal_host(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await real_pool.acquire_session(browser_scope(), "fr", "Europe/Paris")

    with pytest.raises(BrowserRefusal) as refused:
        await session.navigate(corpus.internal_url("/admin"))

    assert refused.value.reason is BrowserRefusalReason.BLOCKED_URL
    assert corpus.internal_hits == []


async def test_the_recorder_tells_which_element_an_action_reached(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    session = await real_pool.acquire_session(browser_scope(), "fr", "Europe/Paris")
    await session.navigate(corpus.public_url("/catalogue"))
    assert session.page is not None

    await session.page.locator("[data-id=cart-B]").click()

    assert await session.page.evaluate("window.__lia_events") == ["click:cart-B"]
