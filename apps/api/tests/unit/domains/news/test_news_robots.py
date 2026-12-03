"""Every News read of a worker shares one robots.txt cache, as the Radio's reads do.

``RobotsCache`` keeps one parsed robots.txt per origin for a day, so that a burst of reads
never becomes a burst of robots.txt requests. A cache built for each read keeps nothing: a
feed swept every few minutes asked its publisher for robots.txt before every sweep.
"""

from uuid import uuid4

import httpx
import pytest

from src.domains.news.collection_repository import NewsCollectionWork
from src.domains.news.contracts import NewsSourceKind, SourceClaim
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import UrlValidationResult

pytestmark = pytest.mark.unit


def _work(url: str) -> NewsCollectionWork:
    claim = SourceClaim(source_id=uuid4(), generation=1, token=uuid4(), fence=1)
    return NewsCollectionWork(
        claim=claim, url=url, kind=NewsSourceKind.RSS, etag=None, last_modified=None
    )


async def test_two_feeds_of_one_publisher_ask_its_robots_txt_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.news import collection
    from src.infrastructure.web_content import fetch

    asked: list[str] = []

    async def validated(url: str) -> UrlValidationResult:
        return UrlValidationResult(valid=True, url=url, resolved_ips=("93.184.216.34",))

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, content=b"User-agent: *\nAllow: /\n")
        return httpx.Response(200, content=b"<rss version='2.0'><channel/></rss>")

    def client(*, timeout: float) -> PinnedAsyncClient:
        return PinnedAsyncClient(transport=httpx.MockTransport(handle), timeout=timeout)

    monkeypatch.setattr(fetch, "validate_url", validated)
    monkeypatch.setattr(collection, "PinnedAsyncClient", client)

    await collection.read_collection_source(_work("https://publisher.example/a.xml"))
    await collection.read_collection_source(_work("https://publisher.example/b.xml"))

    assert asked == ["/robots.txt", "/a.xml", "/b.xml"]
