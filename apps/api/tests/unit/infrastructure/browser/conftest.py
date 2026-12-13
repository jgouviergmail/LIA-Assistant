"""Fixtures of the browser suites: the loopback corpus and a pool on a real Chromium.

The real-browser fixtures are lazy: only tests that request them (marked
``integration``) start a server or a browser.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import pytest
import pytest_asyncio

from src.core.config import settings
from src.infrastructure.browser.pool import BrowserPool
from tests.helpers.browser_harness import CorpusServer, FakeCoordination, start_real_pool


@pytest.fixture
def corpus() -> Iterator[CorpusServer]:
    """The public site (127.0.0.1) and the internal service (127.0.0.2)."""
    with CorpusServer() as server:
        yield server


@pytest.fixture
def coordination_stub(monkeypatch: pytest.MonkeyPatch) -> FakeCoordination:
    """The pool's Redis coordination, in memory."""
    return FakeCoordination().install(monkeypatch)


@pytest_asyncio.fixture
async def real_pool(
    corpus: CorpusServer, coordination_stub: FakeCoordination, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[BrowserPool]:
    """A launched pool whose SSRF verdicts follow the corpus table; closed afterwards.

    Hermetic: it launches its own Chromium even where the deployment runs the browser service
    (``BROWSER_SERVER_ENDPOINT_FILE``); ``test_browser_service_real_browser.py`` drives that one.
    """
    monkeypatch.setattr(settings, "browser_server_endpoint_file", "")
    pool = await start_real_pool(corpus, monkeypatch)
    try:
        yield pool
    finally:
        await pool.close()
