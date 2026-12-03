"""Two declared HTML publication-list shapes, never an unrestricted website crawl."""

from urllib.parse import urlsplit

from lxml import etree
from lxml import html as lxml_html
from lxml.html import HtmlElement

from src.core.constants import NEWS_HTTP_MAX_BYTES_DEFAULT, NEWS_PARSE_MAX_NODES_DEFAULT
from src.domains.news.sources.images import feed_images
from src.domains.news.sources.models import ParsedFeed, ParsedItem, SourceKind
from src.domains.news.sources.normalization import (
    author_names,
    canonical_url,
    source_language,
    text_value,
)
from src.domains.news.sources.parsing import build_item
from src.infrastructure.web_content.encoding import decode_page_checked
from src.infrastructure.web_content.html import image_candidates, plain_text, visible_tree
from src.infrastructure.web_content.metadata import article_metadata


def _same_origin_url(value: object, source_url: str) -> str | None:
    url = canonical_url(text_value(value) or "", source_url)
    if url is None:
        return None
    parts, source = urlsplit(url), urlsplit(source_url)
    return url if (parts.scheme, parts.netloc) == (source.scheme, source.netloc) else None


def _structured_items(tree: HtmlElement, base: str, language: str | None) -> list[ParsedItem]:
    items: list[ParsedItem] = []
    for entry in article_metadata(tree):
        url = _same_origin_url(entry.get("url") or entry.get("@id"), base)
        title = text_value(entry.get("headline") or entry.get("name"))
        if url is not None and title:
            items.append(
                build_item(
                    identity=url,
                    title=plain_text(title),
                    url=url,
                    summary=plain_text(text_value(entry.get("description")) or ""),
                    content="",
                    language=source_language(entry.get("inLanguage")) or language,
                    published=text_value(entry.get("datePublished")),
                    modified=text_value(entry.get("dateModified")),
                    authors=author_names(entry.get("author")),
                    images=feed_images(entry, base),
                )
            )
    return items


def _semantic_items(tree: HtmlElement, base: str, language: str | None) -> list[ParsedItem]:
    items: list[ParsedItem] = []
    for article in tree.iter("article"):
        headings = list(article.iter("h1", "h2", "h3", "h4"))
        if not headings:
            continue
        links = list(headings[0].iter("a"))
        # A heading may be inside the link (a common semantic card shape).
        if not links:
            links = list(headings[0].iterancestors("a"))
        if len(links) != 1:
            continue
        url = _same_origin_url(links[0].get("href"), base)
        title = plain_text(" ".join(headings[0].itertext()), markup=False)
        if url is None or not title:
            continue
        times = list(article.iter("time"))
        summary = " ".join(
            plain_text(" ".join(p.itertext()), markup=False) for p in article.iter("p")
        )
        items.append(
            build_item(
                identity=url,
                title=title,
                url=url,
                summary=summary,
                content="",
                language=language,
                published=times[0].get("datetime") if times else None,
                images=image_candidates(article, base),
            )
        )
    return items


def parse_html_listing(
    content: bytes, *, source_url: str, charset: str | None = None
) -> ParsedFeed:
    """Admit multiple same-origin declared articles, otherwise explain unsupported structure."""
    if len(content) > NEWS_HTTP_MAX_BYTES_DEFAULT:
        return ParsedFeed(False, reason="too_large")
    decoded = decode_page_checked(content, charset)
    if not decoded.lossless:
        return ParsedFeed(False, reason="invalid_feed")
    page = decoded.text
    parser = lxml_html.HTMLParser(no_network=True, huge_tree=False)
    try:
        tree = lxml_html.fromstring(page, parser=parser)
    except etree.ParserError, etree.XMLSyntaxError, ValueError:
        return ParsedFeed(False, reason="unsupported_listing")
    if any(entry.level_name == "FATAL" for entry in parser.error_log):
        return ParsedFeed(False, reason="too_complex")
    if sum(1 for _ in tree.iter()) > NEWS_PARSE_MAX_NODES_DEFAULT:
        return ParsedFeed(False, reason="too_complex")
    language = source_language(tree.get("lang"))
    try:
        declared = _structured_items(tree, source_url, language)
    except UnicodeError:
        return ParsedFeed(False, reason="invalid_feed")
    visible = visible_tree(page)
    semantic = _semantic_items(visible, source_url, language) if visible is not None else []
    # Equivalent JSON-LD/HTML representations denote one item, not two articles.
    by_url = {item.url: item for item in declared}
    for item in semantic:
        by_url.setdefault(item.url, item)
    if len(by_url) < 2:
        return ParsedFeed(False, reason="unsupported_listing")
    titles = list(tree.iter("title"))
    title = plain_text(" ".join(titles[0].itertext()), markup=False) if titles else None
    return ParsedFeed(True, SourceKind.HTML_LISTING, title, language, tuple(by_url.values()))
