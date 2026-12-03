"""News source contracts; literals catch Radio's lossy parsing assumptions."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
CORPUS = Path(__file__).parents[3] / "fixtures" / "news"
FETCHED = datetime(2026, 12, 1, tzinfo=UTC)
SOURCE = "https://example.org/feed"


def test_empty_feed_is_valid_and_keeps_source_language() -> None:
    """Dropping a channel without entries would make a valid subscription impossible."""
    from src.domains.news.sources.parsing import parse_public_feed

    result = parse_public_feed(
        (CORPUS / "empty.rss").read_bytes(), source_url=SOURCE, fetched_at=FETCHED
    )
    assert result.valid
    assert result.kind == "rss"
    assert result.items == ()
    assert result.language == "pt-BR"


def test_correction_keeps_identity_but_changes_revision() -> None:
    """Ignoring a repeated GUID would silently keep a corrected story's old text."""
    from src.domains.news.sources.parsing import parse_public_feed

    original = (CORPUS / "corrections.atom").read_bytes()
    corrected = original.replace(b"Water on the moon", b"Water observation corrected")
    first = parse_public_feed(original, source_url=SOURCE, fetched_at=FETCHED).items[0]
    second = parse_public_feed(corrected, source_url=SOURCE, fetched_at=FETCHED).items[0]
    assert first.identity == second.identity == "urn:science:42"
    assert first.content_hash != second.content_hash
    assert first.url == "https://example.org/article?at_section=science&edition=2"
    assert first.published_at == datetime(2026, 12, 5, 10, tzinfo=UTC)
    assert first.modified_at == datetime(2026, 11, 30, 14, tzinfo=UTC)
    assert first.summary == "A careful observation."


def test_json_feed_preserves_unoffered_language_and_missing_metadata() -> None:
    """Source-language fallback or requiring a title/link would discard legitimate content."""
    from src.domains.news.sources.parsing import parse_public_feed

    result = parse_public_feed(
        (CORPUS / "japanese.json").read_bytes(), source_url=SOURCE, fetched_at=FETCHED
    )
    assert result.valid and result.kind == "json_feed"
    assert result.language == "ja"
    assert len(result.items) == 2
    assert result.items[0].published_at == datetime(2026, 11, 30, 6, tzinfo=UTC)
    assert result.items[1].title is None
    assert result.items[1].url is None
    assert result.items[1].published_at is None
    assert result.items[1].content == "説明だけの短い記事。"


@pytest.mark.parametrize("body", [b"/etc/passwd", b"<html>Not a feed</html>", b"{bad json", b""])
def test_non_feeds_are_explicitly_refused(body: bytes) -> None:
    """A parser must not treat a file path or a failed HTML response as an empty success."""
    from src.domains.news.sources.parsing import parse_public_feed

    result = parse_public_feed(body, source_url=SOURCE, fetched_at=FETCHED)
    assert not result.valid
    assert result.items == ()
    assert result.reason == "invalid_feed"


def test_entities_are_refused_without_reading_files() -> None:
    """An XML entity cannot turn an editor's feed into a local file reader."""
    from src.domains.news.sources.parsing import parse_public_feed

    result = parse_public_feed(
        (CORPUS / "hostile.rss").read_bytes(), source_url=SOURCE, fetched_at=FETCHED
    )
    assert not result.valid and result.reason == "unsafe_xml"
    assert result.items == ()


def test_json_feed_with_utf8_bom_is_not_misclassified_as_xml() -> None:
    from src.domains.news.sources.parsing import parse_public_feed

    result = parse_public_feed(
        b"\xef\xbb\xbf" + (CORPUS / "japanese.json").read_bytes(),
        source_url=SOURCE,
        fetched_at=FETCHED,
    )
    assert result.valid and result.kind == "json_feed" and len(result.items) == 2
