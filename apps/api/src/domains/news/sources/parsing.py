"""Parse bounded RSS, Atom and JSON Feed evidence without Radio's editorial losses.

A feed's body never proves the article is whole: on 31 public feeds measured on 2026-12-13,
most bodies were a teaser, a beginning or a picture's caption. An item with words is an
excerpt; only the publisher's page establishes the whole article (`translation/body.py`).
"""

import io
import json
from collections.abc import Sequence
from dataclasses import dataclass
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

_MEDIA_RSS = "http://search.yahoo.com/mrss/"
_ITEM_TAGS = ("item", "{http://purl.org/rss/1.0/}item", "{http://www.w3.org/2005/Atom}entry")
#: The elements feedparser reads as an item's body (its ``content``).
_BODY_TAGS = frozenset(
    {
        "{http://purl.org/rss/1.0/modules/content/}encoded",
        "{http://www.w3.org/2005/Atom}content",
        "{http://www.w3.org/1999/xhtml}body",
        "body",
        "fullitem",
    }
)
#: The local names it reads as an item's lead (its ``summary``), whatever their namespace.
_LEAD_NAMES = frozenset({"description", "summary", "abstract"})


@dataclass(frozen=True, slots=True)
class _DeclaredWords:
    """What one item's own markup declares, in comparable form (`plain_text`).

    feedparser reads a Media RSS description, a picture's caption, as a second description:
    the item's body when a lead came first, its lead when none did. These sets let the
    parser undo exactly that, and nothing a publisher wrote twice.
    """

    captions: frozenset[str]
    leads: frozenset[str] = frozenset()
    bodies: frozenset[str] = frozenset()

    def promoted(self, words: str, own: frozenset[str]) -> bool:
        """Whether words came from a caption and from none of the item's own elements."""
        if not self.captions or not words:
            return False
        comparable = plain_text(words)
        return comparable in self.captions and comparable not in own


def _words(node: etree._Element) -> str:
    return plain_text("".join(node.itertext()))


def _declared_words(item: etree._Element) -> _DeclaredWords:
    """Read only what a caption could be confused with, and only when the item has a caption."""
    named = [
        (node, etree.QName(node)) for node in item.iterdescendants() if isinstance(node.tag, str)
    ]
    captions = frozenset(
        _words(node)
        for node, name in named
        if name.namespace == _MEDIA_RSS and name.localname == "description"
    )
    if not captions:
        return _DeclaredWords(captions)
    own = [(node, name) for node, name in named if name.namespace != _MEDIA_RSS]
    return _DeclaredWords(
        captions,
        leads=frozenset(_words(node) for node, name in own if name.localname in _LEAD_NAMES),
        bodies=frozenset(_words(node) for node, _ in own if node.tag in _BODY_TAGS),
    )


#: What an entry the parser cannot pair declares: no caption, so feedparser's reading stands.
_UNPAIRED = _DeclaredWords(frozenset())


def _items_words(root: etree._Element, entries: Sequence[object]) -> list[_DeclaredWords]:
    """Each entry's own markup, paired in document order; no caption when the pairing is unsure.

    An entry the parser cannot pair keeps feedparser's reading unchanged: words are never
    dropped on a guess.
    """
    declared = [_declared_words(item) for item in root.iter(*_ITEM_TAGS)]
    if len(declared) != len(entries):
        return [_UNPAIRED] * len(entries)
    return declared


def _item_words(entry: dict[str, object], declared: _DeclaredWords) -> tuple[str, str]:
    """An item's lead and body, never a picture's caption feedparser promoted into either."""
    contents = [mapping(part) for part in sequence(entry.get("content"))]
    body = "\n".join(
        plain_text(text_value(part.get("value")) or "", markup=part.get("type") != "text/plain")
        for part in contents
        if not declared.promoted(text_value(part.get("value")) or "", declared.bodies)
    )
    lead = text_value(entry.get("summary")) or ""
    summary = "" if declared.promoted(lead, declared.leads) else _xml_words(entry, "summary")
    return summary, body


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
    declares_body: bool = False,
    authors: tuple[str, ...] = (),
    images: tuple[ImageCandidate, ...] = (),
) -> ParsedItem:
    """One representation fingerprint, independent of fetch time and reader preferences.

    Its ``coverage`` input says whether the item carries a body, as it did when News shipped,
    so the completeness rule (every feed body is an excerpt) moves no fingerprint: a new one is
    a new revision, judged and prepared again for every reader. Words read differently (a
    caption no longer taken for the article) do make one, once per listed item.
    """
    digest = content_digest(
        {
            "title": title,
            "url": url,
            "summary": summary,
            "content": content,
            "language": language,
            "published": published,
            "modified": modified,
            "coverage": "full" if declares_body else "excerpt",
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
            NewsContentKind.EXCERPT if summary or content else NewsContentKind.UNAVAILABLE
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
        declares_body=bool(content),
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


def _xml_tree(
    content: bytes,
) -> tuple[SourceKind | None, ParseRefusal | None, etree._Element | None]:
    """The feed's kind and its bounded, entity-free tree, or the reason it is refused."""
    parser = etree.XMLParser(
        resolve_entities=False, load_dtd=False, no_network=True, huge_tree=False
    )
    try:
        root = etree.fromstring(content, parser=parser)
    except etree.XMLSyntaxError, ValueError:
        return None, "invalid_feed", None
    if root.getroottree().docinfo.doctype:
        return None, "unsafe_xml", None
    if sum(1 for _ in root.iter()) > NEWS_PARSE_MAX_NODES_DEFAULT:
        return None, "too_complex", None
    if root.tag == "rss" and root.find("channel") is not None:
        return SourceKind.RSS, None, root
    if root.tag == "{http://www.w3.org/2005/Atom}feed":
        return SourceKind.ATOM, None, root
    if root.tag == "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}RDF":
        return SourceKind.RSS, None, root
    return None, "invalid_feed", None


def _xml_words(entry: dict[str, object], key: str) -> str:
    """Visible words of a field, read as markup unless its own detail says plain text.

    feedparser files a later description's detail (a picture's caption) over the lead's: a
    detail speaks for the field only when its value is the field's.
    """
    text = text_value(entry.get(key)) or ""
    detail = mapping(entry.get(f"{key}_detail"))
    plain = detail.get("type") == "text/plain" and text_value(detail.get("value")) == text
    return plain_text(text, markup=not plain)


def _feed_authors(entry: dict[str, object], inherited: tuple[str, ...] = ()) -> tuple[str, ...]:
    """JSON Feed 1.1 prefers authors, with inheritance only when neither spelling exists."""
    if "authors" in entry:
        return author_names(entry["authors"])
    if "author" in entry:
        return author_names(entry["author"])
    return inherited


def _xml_item(
    entry: dict[str, object],
    source_url: str,
    language: str | None,
    authors: tuple[str, ...],
    declared: _DeclaredWords,
) -> ParsedItem:
    summary, body = _item_words(entry, declared)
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
        summary=summary,
        content=body,
        language=item_language or language,
        published=text_value(entry.get("published")),
        modified=text_value(entry.get("updated")),
        declares_body=bool(body),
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
    kind, reason, root = _xml_tree(content)
    if kind is None or root is None:
        return ParsedFeed(False, reason=reason)
    # A byte buffer, never feedparser's filename/URL input form.
    parsed = mapping(feedparser.parse(io.BytesIO(content)))
    feed = mapping(parsed.get("feed"))
    language = source_language(feed.get("language"))
    authors = _feed_authors(feed)
    entries = sequence(parsed.get("entries"))
    items = tuple(
        _xml_item(mapping(entry), source_url, language, authors, declared)
        for entry, declared in zip(entries, _items_words(root, entries), strict=True)
    )
    return ParsedFeed(True, kind, _xml_words(feed, "title") or None, language, items)
