"""Every actual HTTP attempt obtains its own admission after the permissive shaper."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest

from src.domains.connectors.clients.tmdb_admission import AdmissionLost, AttemptPermit
from src.domains.connectors.clients.tmdb_client import TmdbClient

pytestmark = pytest.mark.unit


async def test_each_retry_is_shaped_admitted_and_closed_in_that_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    async def shape() -> None:
        events.append("shape")

    @asynccontextmanager
    async def admit() -> AsyncIterator[AttemptPermit]:
        events.append("admit")
        permit = AttemptPermit(time.monotonic() + 1)
        yield permit
        assert permit.closed
        events.append("closed")

    def transport(request: httpx.Request) -> httpx.Response:
        events.append("http")
        status = 503 if events.count("http") == 1 else 200
        return httpx.Response(status, json={"id": 1})

    monkeypatch.setattr(TmdbClient, "_shape", staticmethod(shape))
    async with TmdbClient(
        "public-fixture-key", transport=httpx.MockTransport(transport), admission=admit
    ) as client:
        assert (await client.get("/tv/1", {}))["id"] == 1
    assert events == ["shape", "admit", "http", "closed"] * 2


async def test_a_late_local_grant_never_opens_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[httpx.Request] = []

    async def shape() -> None:
        return None

    @asynccontextmanager
    async def admit() -> AsyncIterator[AttemptPermit]:
        yield AttemptPermit(time.monotonic() - 1)

    def transport(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={})

    monkeypatch.setattr(TmdbClient, "_shape", staticmethod(shape))
    async with TmdbClient(
        "public-fixture-key", transport=httpx.MockTransport(transport), admission=admit
    ) as client:
        with pytest.raises(AdmissionLost):
            await client.get("/tv/1", {})
    assert requests == []
