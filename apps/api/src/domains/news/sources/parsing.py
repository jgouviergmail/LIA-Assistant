"""Parse bounded RSS, Atom and JSON Feed evidence without Radio's editorial losses."""

import io
import json
from datetime import datetime
from urllib.parse import urlsplit

import feedparser
from lxml import etree

from src.core.constants import NEWS_HTTP_MAX_BYTES_DEFAULT, NEWS_PARSE_MAX_NODES_DEFAULT
from src.domains.news.contracts import NewsContentKind
from src.domains.news.sources.images import feed_images
from src.domains.news.sources.models import ParsedFeed, ParsedItem, ParseRefusal, SourceKind
from src.domains.news.sources.normalization import (
    author_names,
    canonical_url,
    content_digest,
    source_date,
    source_language,
    text_value,
)
from src.infrastructure.web_content.html import ImageCandidate, plain_text
from src.infrastructure.web_content.metadata import json_array as sequence
from src.infrastructure.web_content.metadata import json_object as mapping


def build_item(
    *,
    identity: str | None,
    title: str | None,
    url: str | None,
    summary: str,
    content: str,
    language: str | None,
    published: str | None = None,
    modified: str | None = None,
    full_content: bool = False,
    authors: tuple[str, ...] = (),
    images: tuple[ImageCandidate, ...] = (),
) -> ParsedItem:
    """One representation fingerprint, independent of fetch time and reader preferences."""
    digest = content_digest(
        {
            "title": title,
            "url": url,
            "summary": summary,
            "content": content,
            "language": language,
            "published": published,
            "modified": modified,
            "coverage": "full" if full_content else "excerpt",
            "authors": authors,
            "images": tuple(image.url for image in images),
        }
    )
    return ParsedItem(
        identity=identity or url or f"content:{digest}",
        content_hash=digest,
        title=title,
        url=url,
        summary=summary,
        content=content,
        language=language,
        published_at=source_date(published),
        modified_at=source_date(modified),
        published_raw=published,
        modified_raw=modified,
        content_kind=(
            NewsContentKind.FULL
            if full_content
            else (NewsContentKind.EXCERPT if summary or content else NewsContentKind.UNAVAILABLE)
        ),
        authors=authors,
        images=images,
    )


def _json_item(
    entry: dict[str, object], base: str, language: str | None, authors: tuple[str, ...]
) -> ParsedItem | None:
    identity = text_value(entry.get("id"))
    if not identity:
        return None
    title = text_value(entry.get("title"))
    html_content = text_value(entry.get("content_html"))
    text_content = text_value(entry.get("content_text"))
    content = plain_text(html_content) if html_content else (text_content or "")
    return build_item(
        identity=identity,
        title=title,
        url=canonical_url(text_value(entry.get("url")) or "", base),
        summary=text_value(entry.get("summary")) or "",
        content=content,
        language=source_language(entry.get("language")) or language,
        published=text_value(entry.get("date_published")),
        modified=text_value(entry.get("date_modified")),
        full_content=bool(content),
        authors=_feed_authors(entry, authors),
        images=feed_images(entry, base),
    )


def _json_feed(content: bytes, source_url: str) -> ParsedFeed:
    try:
        raw: object = json.loads(content)
    except ValueError, UnicodeError, RecursionError:
        return ParsedFeed(False, reason="invalid_feed")
    feed = mapping(raw)
    if feed.get("version") not in (
        "https://jsonfeed.org/version/1",
        "https://jsonfeed.org/version/1.1",
    ):
        return ParsedFeed(False, reason="invalid_feed")
    raw_items = feed.get("items")
    if not isinstance(raw_items, list):
        return ParsedFeed(False, reason="invalid_feed")
    if len(raw_items) > NEWS_PARSE_MAX_NODES_DEFAULT:
        return ParsedFeed(False, reason="too_complex")
    language = source_language(feed.get("language"))
    authors = _feed_authors(feed)
    items: list[ParsedItem] = []
    for raw_item in raw_items:
        item = _json_item(mapping(raw_item), source_url, language, authors)
        if item is None:
            return ParsedFeed(False, reason="invalid_feed")
        items.append(item)
    return ParsedFeed(
        True,
        SourceKind.JSON_FEED,
        text_value(feed.get("title")),
        language,
        tuple(items),
        expired=feed.get("expired") is True,
    )


def _xml_kind(content: bytes) -> tuple[SourceKind | None, ParseRefusal | None]:
    parser = etree.XMLParser(
        resolve_entities=False, load_dtd=False, no_network=True, huge_tree=False
    )
    try:
        root = etree.fromstring(content, parser=parser)
    except etree.XMLSyntaxError, ValueError:
        return None, "invalid_feed"
    if root.getroottree().docinfo.doctype:
        return None, "unsafe_xml"
    if sum(1 for _ in root.iter()) > NEWS_PARSE_MAX_NODES_DEFAULT:
        return None, "too_complex"
    if root.tag == "rss" and root.find("channel") is not None:
        return SourceKind.RSS, None
    if root.tag == "{http://www.w3.org/2005/Atom}feed":
        return SourceKind.ATOM, None
    if root.tag == "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}RDF":
        return SourceKind.RSS, None
    return None, "invalid_feed"


def _xml_words(entry: dict[str, object], key: str) -> str:
    text = text_value(entry.get(key)) or ""
    detail = mapping(entry.get(f"{key}_detail"))
    return plain_text(text, markup=detail.get("type") != "text/plain")


def _feed_authors(entry: dict[str, object], inherited: tuple[str, ...] = ()) -> tuple[str, ...]:
    """JSON Feed 1.1 prefers authors, with inheritance only when neither spelling exists."""
    if "authors" in entry:
        return author_names(entry["authors"])
    if "author" in entry:
        return author_names(entry["author"])
    return inherited


def _xml_item(
    entry: dict[str, object], source_url: str, language: str | None, authors: tuple[str, ...]
) -> ParsedItem:
    contents = [mapping(part) for part in sequence(entry.get("content"))]
    body = "\n".join(
        plain_text(text_value(part.get("value")) or "", markup=part.get("type") != "text/plain")
        for part in contents
    )
    item_language = source_language(entry.get("language"))
    if item_language is None:
        item_language = source_language(mapping(entry.get("title_detail")).get("language"))
    link = text_value(entry.get("link")) or ""
    # feedparser promotes a GUID to a link by default. An opaque identifier
    # must not turn into a relative page URL merely because urljoin accepts it.
    if (
        not entry.get("links")
        and entry.get("guidislink")
        and urlsplit(link).scheme not in ("http", "https")
    ):
        link = ""
    return build_item(
        identity=text_value(entry.get("id")) or text_value(entry.get("guid")),
        title=_xml_words(entry, "title") or None,
        url=canonical_url(link, source_url),
        summary=_xml_words(entry, "summary"),
        content=body,
        language=item_language or language,
        published=text_value(entry.get("published")),
        modified=text_value(entry.get("updated")),
        full_content=bool(body),
        authors=_feed_authors(entry, authors),
        images=feed_images(entry, source_url),
    )


def parse_public_feed(content: bytes, *, source_url: str, fetched_at: datetime) -> ParsedFeed:
    """Return source evidence or an explicit refusal; a valid empty feed remains subscribable.

    Args:
        content: Public body bytes, never a filename or URL passed to feedparser.
        source_url: The validated final fetch URL, used for relative article links.
        fetched_at: The observation instant; never substituted for publisher dates.

    Returns:
        An immutable parsed feed. The caller offloads CPU parsing from the event loop.

    Raises:
        ValueError: The caller supplied a naive observation instant.
    """
    if fetched_at.tzinfo is None:
        raise ValueError("An aware observation instant is required")
    if len(content) > NEWS_HTTP_MAX_BYTES_DEFAULT:
        return ParsedFeed(False, reason="too_large")
    if content.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
        try:
            return _json_feed(content, source_url)
        except UnicodeError:
            return ParsedFeed(False, reason="invalid_feed")
    kind, reason = _xml_kind(content)
    if kind is None:
        return ParsedFeed(False, reason=reason)
    # A byte buffer, never feedparser's filename/URL input form.
    parsed = mapping(feedparser.parse(io.BytesIO(content)))
    feed = mapping(parsed.get("feed"))
    language = source_language(feed.get("language"))
    authors = _feed_authors(feed)
    items = tuple(
        _xml_item(mapping(entry), source_url, language, authors)
        for entry in sequence(parsed.get("entries"))
    )
    return ParsedFeed(True, kind, _xml_words(feed, "title") or None, language, items)
