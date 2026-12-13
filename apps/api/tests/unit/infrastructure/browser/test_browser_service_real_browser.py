"""One Chromium for every worker: the browser service, end to end (ADR-059 amendment (h)).

The service launches its browser, binds it and publishes the address; a worker's pool
connects through that address, and what it does stays its own — its routes run in the
worker, so the network guard judges every request as before. A service that ends and starts
again publishes another address, and the worker reconnects to it.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.infrastructure.browser.errors import BrowserRefusal, BrowserRefusalReason
from tests.helpers.browser_harness import (
    CorpusServer,
    FakeCoordination,
    browser_service,
    start_real_pool,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def service_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where the service publishes its address; the API's pool reads it there."""
    endpoint = tmp_path / "browser" / "endpoint"
    monkeypatch.setattr(settings, "browser_server_endpoint_file", str(endpoint))
    return endpoint


async def test_a_worker_drives_the_service_browser_and_its_guard_still_judges(
    service_settings: Path,
    corpus: CorpusServer,
    coordination_stub: FakeCoordination,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with browser_service(service_settings) as address:
        assert address.startswith("ws://127.0.0.1:")
        assert len(address.rsplit("/", 1)[1]) == 32  # the token is the capability
        pool = await start_real_pool(corpus, monkeypatch)
        try:
            session = await pool.acquire_session(BrowserScope(uuid4(), uuid4()))
            view = await session.navigate(corpus.public_url("/forms"))
            assert "Formulaires" in view.title
            with pytest.raises(BrowserRefusal) as refused:
                await session.navigate(corpus.internal_url("/"))
            assert refused.value.reason is BrowserRefusalReason.BLOCKED_URL
            assert corpus.internal_hits == []
        finally:
            await pool.close()
    assert not service_settings.exists()  # a stopped service leaves no address behind


async def test_a_worker_reconnects_to_a_service_that_started_again(
    service_settings: Path,
    corpus: CorpusServer,
    coordination_stub: FakeCoordination,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "browser_relaunch_backoff_seconds", 0)
    async with browser_service(service_settings) as first:
        pool = await start_real_pool(corpus, monkeypatch)
    try:
        async with browser_service(service_settings) as second:
            assert second != first  # a new browser, a new token
            session = await pool.acquire_session(BrowserScope(uuid4(), uuid4()))
            view = await session.navigate(corpus.public_url("/forms"))
            assert "Formulaires" in view.title
    finally:
        await pool.close()
