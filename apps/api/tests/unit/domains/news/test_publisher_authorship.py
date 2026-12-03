"""Publisher attribution survives parsing and encryption without fabricated authors."""

import json
from datetime import UTC, datetime

import pytest

from src.domains.news.content import item_content, open_content, seal_content
from src.domains.news.sources.parsing import parse_public_feed

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 1, tzinfo=UTC)


def test_json_authors_inherit_only_when_absent_and_new_spelling_wins() -> None:
    body = json.dumps(
        {
            "version": "https://jsonfeed.org/version/1.1",
            "title": "News",
            "authors": [{"name": "Feed writer"}],
            "items": [
                {"id": "one", "content_text": "First"},
                {
                    "id": "two",
                    "content_text": "Second",
                    "authors": [{"name": "Named writer"}],
                    "author": {"name": "Old writer"},
                },
                {"id": "three", "content_text": "Third", "authors": []},
            ],
        }
    ).encode()
    feed = parse_public_feed(body, source_url="https://example.test/feed", fetched_at=NOW)
    assert feed.valid
    assert [item.authors for item in feed.items] == [("Feed writer",), ("Named writer",), ()]
    stored = item_content(feed.items[1])
    assert open_content(seal_content(stored)).authors == ("Named writer",)


def test_atom_authors_are_preserved_and_corrections_change_the_revision() -> None:
    template = """<feed xmlns="http://www.w3.org/2005/Atom"><title>Reports</title>
    <entry><id>one</id><title>Report</title><author><name>{name}</name></author>
    <content>Evidence.</content></entry></feed>"""
    first = parse_public_feed(
        template.format(name="A. Writer").encode(),
        source_url="https://example.test/feed",
        fetched_at=NOW,
    )
    revised = parse_public_feed(
        template.format(name="B. Writer").encode(),
        source_url="https://example.test/feed",
        fetched_at=NOW,
    )
    assert first.items[0].authors == ("A. Writer",)
    assert revised.items[0].authors == ("B. Writer",)
    assert first.items[0].identity == revised.items[0].identity
    assert first.items[0].content_hash != revised.items[0].content_hash
