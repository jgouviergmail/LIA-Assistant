"""Discovery proves candidates with real parsing and the real pinned transport boundary."""

from pathlib import Path

import httpx
import pytest

from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import UrlValidationResult

pytestmark = pytest.mark.unit
CORPUS = Path(__file__).parents[3] / "fixtures" / "news"


def wire(monkeypatch: pytest.MonkeyPatch, responses: dict[str, bytes | int]) -> list[str]:
    """Use a real client/response/parse stack; replace only external DNS and HTTP."""
    from src.domains.news.sources import discovery
    from src.infrastructure.web_content import fetch

    calls: list[str] = []

    async def validated(url: str) -> UrlValidationResult:
        return UrlValidationResult(valid=True, url=url, resolved_ips=("93.184.216.34",))

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append(path)
        value = responses.get(path, 404)
        if isinstance(value, int):
            return httpx.Response(value)
        return httpx.Response(200, content=value)

    def factory(*, timeout: float) -> PinnedAsyncClient:
        return PinnedAsyncClient(transport=httpx.MockTransport(handle), timeout=timeout)

    monkeypatch.setattr(fetch, "validate_url", validated)
    monkeypatch.setattr(discovery, "PinnedAsyncClient", factory)
    return calls


async def test_empty_feed_is_a_subscribable_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.domains.news.sources.discovery import DiscoveryPolicy, discover_source

    calls = wire(monkeypatch, {"/empty": (CORPUS / "empty.rss").read_bytes()})
    result = await discover_source("https://example.org/empty", policy=DiscoveryPolicy())
    assert result.status == "ready" and len(result.candidates) == 1
    assert result.candidates[0].feed.items == ()
    assert calls == ["/robots.txt", "/empty"]


async def test_dead_advertised_feed_does_not_hide_conventional_feed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.news.sources.discovery import DiscoveryPolicy, discover_source

    calls = wire(
        monkeypatch,
        {
            "/": (CORPUS / "listing.html").read_bytes(),
            "/feed/": (CORPUS / "empty.rss").read_bytes(),
        },
    )
    result = await discover_source("https://example.org/", policy=DiscoveryPolicy())
    assert result.status == "ready"
    assert result.candidates[0].url == "https://example.org/feed/"
    assert "/broken.xml" in calls and "/feed/" in calls


async def test_all_working_advertised_candidates_are_returned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.news.sources.discovery import DiscoveryPolicy, discover_source

    page = b'<link rel="alternate" type="application/rss+xml" href="/one"><link rel="alternate" type="application/feed+json" href="/two">'
    calls = wire(
        monkeypatch,
        {
            "/": page,
            "/one": (CORPUS / "empty.rss").read_bytes(),
            "/two": (CORPUS / "japanese.json").read_bytes(),
        },
    )
    result = await discover_source("https://example.org/", policy=DiscoveryPolicy())
    assert result.status == "multiple"
    assert [candidate.url for candidate in result.candidates] == [
        "https://example.org/one",
        "https://example.org/two",
    ]
    assert "/feed/" not in calls


async def test_semantic_html_is_admitted_only_after_feed_discovery_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.news.sources.discovery import DiscoveryPolicy, discover_source

    calls = wire(monkeypatch, {"/": (CORPUS / "semantic-listing.html").read_bytes()})
    result = await discover_source("https://example.org/", policy=DiscoveryPolicy())
    assert result.status == "ready" and result.candidates[0].feed.kind == "html_listing"
    assert "/feed/" in calls


async def test_robots_refusal_prevents_every_source_read(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.domains.news.sources.discovery import DiscoveryPolicy, discover_source

    calls = wire(monkeypatch, {"/robots.txt": b"User-agent: *\nDisallow: /\n"})
    result = await discover_source("https://example.org/", policy=DiscoveryPolicy())
    assert result.status == "blocked" and not result.candidates
    assert calls == ["/robots.txt"]


async def test_candidate_budget_is_published_when_discovery_is_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.news.sources.discovery import DiscoveryPolicy, discover_source

    page = b'<link rel="alternate" type="application/rss+xml" href="/one"><link rel="alternate" type="application/rss+xml" href="/two">'
    calls = wire(monkeypatch, {"/": page, "/one": (CORPUS / "empty.rss").read_bytes()})
    result = await discover_source("https://example.org/", policy=DiscoveryPolicy(max_candidates=1))
    assert result.limited and result.attempted_candidates == 1
    assert "/two" not in calls


async def test_redirect_cannot_bypass_destination_robots(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first publisher's permission says nothing about the redirected publisher."""
    from src.domains.news.sources import discovery
    from src.infrastructure.web_content import fetch

    seen: list[tuple[str, str]] = []

    async def validated(url: str) -> UrlValidationResult:
        return UrlValidationResult(valid=True, url=url, resolved_ips=("93.184.216.34",))

    def handle(request: httpx.Request) -> httpx.Response:
        host, path = request.headers["host"], request.url.path
        seen.append((host, path))
        if host == "example.org":
            return (
                httpx.Response(404)
                if path == "/robots.txt"
                else httpx.Response(302, headers={"Location": "https://blocked.example/feed"})
            )
        if path == "/robots.txt":
            return httpx.Response(200, content=b"User-agent: *\nDisallow: /\n")
        return httpx.Response(200, content=(CORPUS / "empty.rss").read_bytes())

    def factory(*, timeout: float) -> PinnedAsyncClient:
        return PinnedAsyncClient(transport=httpx.MockTransport(handle), timeout=timeout)

    monkeypatch.setattr(fetch, "validate_url", validated)
    monkeypatch.setattr(discovery, "PinnedAsyncClient", factory)
    result = await discovery.discover_source(
        "https://example.org/", policy=discovery.DiscoveryPolicy()
    )
    assert result.status == "blocked"
    assert ("blocked.example", "/robots.txt") in seen
    assert ("blocked.example", "/feed") not in seen
