"""A real drip response cannot outlive the refresh exchange's declared total budget."""

import asyncio
from dataclasses import replace

import pytest
from tenacity import wait_fixed

from src.core.config import settings
from src.domains.connectors import oauth_refresh
from src.domains.connectors import oauth_refresh_exchange as exchange
from tests.helpers.oauth_token_server import TokenReply, token_server

pytestmark = pytest.mark.unit


@pytest.fixture
def short_exchange(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the supported minimum phase timeout, retaining the actual native HTTP client."""
    monkeypatch.setattr(settings, "http_timeout_oauth", 1.0)
    monkeypatch.setattr(exchange, "OAUTH_REFRESH_ATTEMPTS", 1)


def _endpoint(url: str) -> exchange.TokenEndpoint:
    return exchange.TokenEndpoint(
        "google", url, "synthetic-client", "synthetic-secret", False, False
    )


async def _refresh(url: str) -> exchange.RefreshedToken:
    return await exchange.exchange_refresh_token(
        _endpoint(url), refresh_token="synthetic-refresh", scopes=(), owner_id=None
    )


async def test_fragments_below_the_read_timeout_cannot_outlive_the_claim(
    short_exchange: None,
) -> None:
    """Removing the total deadline lets this genuine HTTP response succeed after the lease."""
    interval = settings.http_timeout_oauth / 4
    fragments = int((oauth_refresh.claim_ttl_seconds() + 1) / interval)
    reply = TokenReply(parts=(b" ",) * fragments + TokenReply().parts, interval=interval)
    async with token_server(reply) as server:
        started = asyncio.get_running_loop().time()
        with pytest.raises(exchange.RefreshRefused) as refusal:
            await _refresh(server.url)
        elapsed = asyncio.get_running_loop().time() - started
        assert refusal.value.reason is exchange.RefreshRefusal.TRANSIENT
        assert refusal.value.status_code is None
        assert elapsed < oauth_refresh.claim_ttl_seconds()
        assert server.requests == 1
        assert await asyncio.wait_for(server.disconnected.get(), 2) == 1


async def test_the_deadline_is_shared_by_retries_not_restarted_per_attempt(
    short_exchange: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An outage plus a slow second response consumes one budget, including the wait."""
    monkeypatch.setattr(exchange, "OAUTH_REFRESH_ATTEMPTS", 2)
    monkeypatch.setattr(exchange, "OAUTH_REFRESH_WAIT_MIN_SECONDS", 0)
    monkeypatch.setattr(exchange, "OAUTH_REFRESH_WAIT_MAX_SECONDS", 0)
    monkeypatch.setattr(exchange, "_retry_wait", lambda: wait_fixed(0))
    reply = TokenReply(parts=(b" ",) * 6 + TokenReply().parts, interval=0.25)
    async with token_server(replace(reply, status=503), reply) as server:
        with pytest.raises(exchange.RefreshRefused) as refusal:
            await _refresh(server.url)
        assert refusal.value.reason is exchange.RefreshRefusal.TRANSIENT
        assert server.requests == 2


async def test_external_cancellation_closes_the_socket_without_retry_or_revocation(
    short_exchange: None,
) -> None:
    reply = TokenReply(parts=(b" ",) * 40 + TokenReply().parts, interval=0.25)
    async with token_server(reply) as server:
        task = asyncio.create_task(_refresh(server.url))
        try:
            assert await asyncio.wait_for(server.arrivals.get(), 2) == 1
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert await asyncio.wait_for(server.disconnected.get(), 2) == 1
            assert server.requests == 1
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def test_a_short_fragmented_answer_still_rotates_the_token(short_exchange: None) -> None:
    reply = TokenReply(parts=(b" ",) * 2 + TokenReply().parts, interval=0.05)
    async with token_server(reply) as server:
        token = await _refresh(server.url)
        assert (token.access_token, token.refresh_token) == ("fresh", "rotated")
        assert server.requests == 1


async def test_deadline_interrupts_backoff_before_another_request(
    short_exchange: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The deadline also owns retry waits; expiration must never send another POST."""
    monkeypatch.setattr(exchange, "OAUTH_REFRESH_ATTEMPTS", 2)
    monkeypatch.setattr(exchange, "OAUTH_REFRESH_WAIT_MIN_SECONDS", 2)
    monkeypatch.setattr(exchange, "OAUTH_REFRESH_WAIT_MAX_SECONDS", 2)
    # A slow but continuously readable first answer spends the attempt budget
    # before its native two-second backoff can finish.
    reply = TokenReply(parts=(b" ",) * 10 + TokenReply().parts, interval=0.25, status=503)
    async with token_server(reply, TokenReply()) as server:
        with pytest.raises(exchange.RefreshRefused) as refusal:
            await _refresh(server.url)
        assert refusal.value.reason is exchange.RefreshRefusal.TRANSIENT
        assert server.requests == 1


async def test_a_short_outage_can_still_retry_successfully(
    short_exchange: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(exchange, "OAUTH_REFRESH_ATTEMPTS", 2)
    monkeypatch.setattr(exchange, "_retry_wait", lambda: wait_fixed(0))
    async with token_server(TokenReply(status=503), TokenReply()) as server:
        token = await _refresh(server.url)
        assert (token.access_token, token.refresh_token) == ("fresh", "rotated")
        assert server.requests == 2
