"""Subscription previews expose bounded verified references, never untranslated publisher prose."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.domains.news import discovery_receipts
from src.domains.news.contracts import NewsSourceKind
from src.domains.news.sources.discovery import DiscoveryCandidate, DiscoveryPolicy, DiscoveryResult
from src.domains.news.sources.models import ParsedFeed, ParsedItem

pytestmark = pytest.mark.unit


async def test_preview_keeps_exact_total_and_dated_references_without_publisher_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    items = tuple(
        ParsedItem(
            identity=str(index),
            content_hash=str(index),
            title="Private foreign title",
            url=f"https://publisher.test/article/{index}",
            summary="Untranslated summary",
            content="Untranslated body",
            language="de",
            published_at=datetime(2026, 12, 1, tzinfo=UTC),
            modified_at=None,
        )
        for index in range(7)
    )

    async def discover(url: str, *, policy: DiscoveryPolicy) -> DiscoveryResult:
        assert url == "https://publisher.test/feed"
        return DiscoveryResult(
            "ready",
            (
                DiscoveryCandidate(
                    url,
                    ParsedFeed(
                        valid=True,
                        kind=NewsSourceKind.RSS,
                        items=items,
                    ),
                ),
            ),
            attempted_candidates=1,
        )

    monkeypatch.setattr(discovery_receipts, "discover_source", discover)
    result = await discovery_receipts.preview_source(uuid4(), "https://publisher.test/feed")
    candidate = result.model_dump(mode="json")["candidates"][0]
    assert candidate["article_count"] == 7
    assert candidate["samples"] == [
        {"url": f"https://publisher.test/article/{index}", "published_at": "2026-12-01T00:00:00Z"}
        for index in range(3)
    ]
    assert "Untranslated" not in result.model_dump_json()
    assert "Private foreign" not in result.model_dump_json()
