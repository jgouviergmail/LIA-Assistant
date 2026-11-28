"""Paid weather enrichment owns every sibling until it settles, including failure."""

import asyncio
from uuid import uuid4

import pytest
from structlog.testing import capture_logs

from src.domains.agents.tools import weather_environment_enrichment as enrichment
from src.domains.connectors.clients.google_environment_client import GoogleEnvironmentClient

pytestmark = pytest.mark.unit


async def test_failed_air_quality_joins_pollen_before_closing_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An early refusal cannot close the shared client or exit its spend owner."""
    pollen_started = asyncio.Event()
    pollen_finished = asyncio.Event()
    release = asyncio.Event()
    client_closed = asyncio.Event()
    fail = asyncio.Event()

    async def no_cache() -> None:
        raise ConnectionError("disposable cache unavailable")

    async def air_quality(self: GoogleEnvironmentClient, **kwargs: object) -> dict[str, object]:
        await pollen_started.wait()
        fail.set()
        raise TimeoutError("controlled refusal")

    async def pollen(self: GoogleEnvironmentClient, **kwargs: object) -> dict[str, object]:
        pollen_started.set()
        await release.wait()
        pollen_finished.set()
        return {"days": []}

    async def close(self: GoogleEnvironmentClient) -> None:
        client_closed.set()

    monkeypatch.setattr(enrichment, "_get_redis", no_cache)
    monkeypatch.setattr(GoogleEnvironmentClient, "get_air_quality", air_quality)
    monkeypatch.setattr(GoogleEnvironmentClient, "get_pollen_forecast", pollen)
    monkeypatch.setattr(GoogleEnvironmentClient, "close", close)
    reading = asyncio.create_task(enrichment.fetch_environment_extras(uuid4(), 1, 2, "en"))
    try:
        await asyncio.wait_for(fail.wait(), timeout=1)
        for _ in range(10):
            await asyncio.sleep(0)
        assert not reading.done(), "the billed sibling outlived its accounting owner"
        assert not client_closed.is_set(), "the client closed beneath its pending request"
    finally:
        release.set()
        await asyncio.wait_for(pollen_finished.wait(), timeout=1)
        assert await reading is None
    assert client_closed.is_set()


@pytest.mark.parametrize("repeat_cancellation", [False, True])
async def test_cancellation_joins_requests_before_closing_client(
    monkeypatch: pytest.MonkeyPatch, repeat_cancellation: bool
) -> None:
    """Even repeated cancellation waits for the child's resource cleanup."""
    pollen_started = asyncio.Event()
    cleanup_started = asyncio.Event()
    cleanup_finished = asyncio.Event()
    release_cleanup = asyncio.Event()
    client_closed = asyncio.Event()

    async def no_cache() -> None:
        raise ConnectionError("disposable cache unavailable")

    async def air_quality(self: GoogleEnvironmentClient, **kwargs: object) -> dict[str, object]:
        await asyncio.Event().wait()
        return {}

    async def pollen(self: GoogleEnvironmentClient, **kwargs: object) -> dict[str, object]:
        try:
            pollen_started.set()
            await asyncio.Event().wait()
            return {"days": []}
        finally:
            cleanup_started.set()
            await release_cleanup.wait()
            cleanup_finished.set()

    async def close(self: GoogleEnvironmentClient) -> None:
        client_closed.set()

    monkeypatch.setattr(enrichment, "_get_redis", no_cache)
    monkeypatch.setattr(GoogleEnvironmentClient, "get_air_quality", air_quality)
    monkeypatch.setattr(GoogleEnvironmentClient, "get_pollen_forecast", pollen)
    monkeypatch.setattr(GoogleEnvironmentClient, "close", close)
    reading = asyncio.create_task(enrichment.fetch_environment_extras(uuid4(), 1, 2, "en"))
    try:
        await asyncio.wait_for(pollen_started.wait(), timeout=1)
        reading.cancel()
        await asyncio.wait_for(cleanup_started.wait(), timeout=1)
        if repeat_cancellation:
            reading.cancel()
        for _ in range(10):
            await asyncio.sleep(0)
        assert not reading.done(), "the owner returned before its cancelled request closed"
        assert not client_closed.is_set(), "the request still needs its client"
    finally:
        release_cleanup.set()
        with pytest.raises(asyncio.CancelledError):
            await reading
    assert cleanup_finished.is_set()
    assert client_closed.is_set()


async def test_provider_refusal_logs_facts_without_private_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An upstream error's wording may contain location or credential details."""

    async def no_cache() -> None:
        raise ConnectionError("disposable cache unavailable")

    async def air_quality(self: GoogleEnvironmentClient, **kwargs: object) -> dict[str, object]:
        raise RuntimeError("private-location-and-provider-key")

    async def pollen(self: GoogleEnvironmentClient, **kwargs: object) -> dict[str, object]:
        return {"days": []}

    async def close(self: GoogleEnvironmentClient) -> None:
        return None

    monkeypatch.setattr(enrichment, "_get_redis", no_cache)
    monkeypatch.setattr(GoogleEnvironmentClient, "get_air_quality", air_quality)
    monkeypatch.setattr(GoogleEnvironmentClient, "get_pollen_forecast", pollen)
    monkeypatch.setattr(GoogleEnvironmentClient, "close", close)
    with capture_logs() as records:
        assert await enrichment.fetch_environment_extras(uuid4(), 1, 2, "en") is None
    warnings = [record for record in records if record["log_level"] == "warning"]
    assert warnings == [
        {
            "event": "environment_enrichment_failed",
            "error_type": "RuntimeError",
            "log_level": "warning",
        }
    ]
