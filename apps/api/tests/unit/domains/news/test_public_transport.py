"""The common public reader preserves backpressure and rejects unsafe validators."""

import httpx
import pytest

from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import UrlValidationResult

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("retry_after", ["120", "Wed, 02 Dec 2026 10:00:00 GMT"])
async def test_backpressure_retains_the_publisher_header(
    monkeypatch: pytest.MonkeyPatch, retry_after: str
) -> None:
    """The scheduler can respect both Retry-After shapes without parsing error prose."""
    from src.infrastructure.web_content import fetch

    async def validated(url: str) -> UrlValidationResult:
        return UrlValidationResult(valid=True, url=url, resolved_ips=("93.184.216.34",))

    monkeypatch.setattr(fetch, "validate_url", validated)

    def response(request: httpx.Request) -> httpx.Response:
        assert request.headers["user-agent"] == "LIA-News/1.0"
        return httpx.Response(429, headers={"Retry-After": retry_after})

    async with PinnedAsyncClient(transport=httpx.MockTransport(response)) as client:
        result = await fetch.fetch_public(
            client, "https://example.org/", max_bytes=1024, user_agent="LIA-News/1.0"
        )
    assert result.outcome is fetch.FetchOutcome.HTTP_ERROR
    assert result.status == 429 and result.retry_after == retry_after


async def test_invalid_cached_validator_is_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """A corrupted legacy validator must not poison every subsequent refresh."""
    from src.infrastructure.web_content import fetch

    async def validated(url: str) -> UrlValidationResult:
        return UrlValidationResult(valid=True, url=url, resolved_ips=("93.184.216.34",))

    monkeypatch.setattr(fetch, "validate_url", validated)

    def response(request: httpx.Request) -> httpx.Response:
        assert "if-none-match" not in request.headers
        assert "if-modified-since" not in request.headers
        return httpx.Response(200, content=b"ok")

    async with PinnedAsyncClient(transport=httpx.MockTransport(response)) as client:
        result = await fetch.fetch_public(
            client,
            "https://example.org/",
            max_bytes=1024,
            etag="bad\r\nheader",
            last_modified="é",
            user_agent="LIA-News/1.0",
        )
    assert result.content == b"ok"
