"""Bounded failure paths do not publish partial or invented source evidence."""

import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from src.core.constants import NEWS_HTTP_MAX_BYTES_DEFAULT, NEWS_LANGUAGE_MAX_CHARACTERS_DEFAULT
from src.domains.news.sources import discovery
from src.domains.news.sources.parsing import parse_public_feed
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import UrlValidationResult
from src.infrastructure.web_content import fetch
from src.infrastructure.web_content.language import identify_language

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "body",
    [
        b'{"version":"invalid","items":[]}',
        b'{"version":"https://jsonfeed.org/version/1","items":{}}',
        b'{"version":"https://jsonfeed.org/version/1","items":[{"title":"No identity"}]}',
        b'{"version":"https://jsonfeed.org/version/1","items":[{"id":"one","title":"\\ud800"}]}',
        b'{"version":"https://jsonfeed.org/version/1","title":"\\udc00","items":[]}',
    ],
)
def test_invalid_json_contract_is_a_refusal(body: bytes) -> None:
    result = parse_public_feed(body, source_url="https://example.org", fetched_at=datetime.now(UTC))
    assert not result.valid and result.reason == "invalid_feed"


def test_valid_json_surrogate_pair_is_a_unicode_character() -> None:
    result = parse_public_feed(
        b'{"version":"https://jsonfeed.org/version/1","items":[{"id":"one","title":"\\ud83d\\ude80"}]}',
        source_url="https://example.org",
        fetched_at=datetime.now(UTC),
    )
    assert result.valid and result.items[0].title == "\U0001f680"


def test_feed_input_limit_refuses_instead_of_publishing_a_prefix() -> None:
    result = parse_public_feed(
        b" " * (NEWS_HTTP_MAX_BYTES_DEFAULT + 1),
        source_url="https://example.org",
        fetched_at=datetime.now(UTC),
    )
    assert not result.valid and result.reason == "too_large" and result.items == ()


async def test_long_language_evidence_is_never_sampled_as_if_complete() -> None:
    result = await identify_language("English " * (NEWS_LANGUAGE_MAX_CHARACTERS_DEFAULT // 8 + 1))
    assert result.language is None and result.reason == "too_large"


async def test_discovery_timeout_closes_owned_client(monkeypatch: pytest.MonkeyPatch) -> None:
    instances: list[PinnedAsyncClient] = []

    async def validated(url: str) -> UrlValidationResult:
        return UrlValidationResult(valid=True, url=url, resolved_ips=("93.184.216.34",))

    async def handle(request: httpx.Request) -> httpx.Response:
        await asyncio.Event().wait()
        raise AssertionError("Timeout must cancel the response wait")

    def factory(*, timeout: float) -> PinnedAsyncClient:
        client = PinnedAsyncClient(transport=httpx.MockTransport(handle), timeout=timeout)
        instances.append(client)
        return client

    monkeypatch.setattr(fetch, "validate_url", validated)
    monkeypatch.setattr(discovery, "PinnedAsyncClient", factory)
    result = await discovery.discover_source(
        "https://example.org", policy=discovery.DiscoveryPolicy(timeout_seconds=0.01)
    )
    assert result.status == "timed_out" and result.limited
    assert instances and all(client.is_closed for client in instances)


def test_an_opaque_rss_guid_is_not_a_publisher_article_link() -> None:
    """feedparser synthesizes link=guid; a non-URL identifier grants no page-read authority."""
    from datetime import UTC, datetime

    from src.domains.news.sources.parsing import parse_public_feed

    parsed = parse_public_feed(
        b'<rss version="2.0"><channel><title>Fixture</title><item><guid>opaque-identity</guid>'
        b"<title>Report</title><description>Evidence.</description></item></channel></rss>",
        source_url="https://example.org/feed",
        fetched_at=datetime.now(UTC),
    )
    assert parsed.valid and parsed.items[0].identity == "opaque-identity"
    assert parsed.items[0].url is None
