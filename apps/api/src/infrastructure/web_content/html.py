"""Deterministic visible article blocks; no raw publisher HTML reaches a consumer."""

import hashlib
from dataclasses import dataclass
from typing import Literal

from lxml import etree
from lxml import html as lxml_html
from lxml.html import HtmlElement
from readability import Document
from readability.readability import Unparseable

from src.core.constants import (
    NEWS_HTTP_MAX_BYTES_DEFAULT,
    NEWS_IMAGE_CANDIDATES_MAX,
    NEWS_PARSE_MAX_NODES_DEFAULT,
    NEWS_TEXT_MAX_BYTES_DEFAULT,
)
from src.infrastructure.web_content.encoding import decode_page_checked
from src.infrastructure.web_content.metadata import declares_restricted_article
from src.infrastructure.web_content.urls import public_reference

BlockKind = Literal["heading", "paragraph", "list_item", "quote", "caption"]
ExtractionRefusal = Literal[
    "no_article", "too_large", "too_complex", "ambiguous_article", "restricted", "invalid_encoding"
]
_UNREAD = frozenset(
    {
        "script",
        "style",
        "template",
        "noscript",
        "iframe",
        "object",
        "embed",
        "nav",
        "footer",
        "form",
        "button",
        "svg",
    }
)
_BLOCK_KINDS: dict[str, BlockKind] = {
    "h1": "heading",
    "h2": "heading",
    "h3": "heading",
    "h4": "heading",
    "h5": "heading",
    "h6": "heading",
    "p": "paragraph",
    "li": "list_item",
    "blockquote": "quote",
    "figcaption": "caption",
    "pre": "paragraph",
}
#: Phrasing elements (HTML's « phrasing content », read ones only): words set in them belong to
#: the sentence around them. Any other element, ``br`` and unknown tags included, is a boundary,
#: so an unforeseen element may split a sentence but never merge two blocks.
_PHRASING = frozenset(
    {
        "a",
        "abbr",
        "b",
        "bdi",
        "bdo",
        "cite",
        "code",
        "data",
        "del",
        "dfn",
        "em",
        "font",
        "i",
        "img",
        "ins",
        "kbd",
        "label",
        "mark",
        "picture",
        "q",
        "rp",
        "rt",
        "ruby",
        "s",
        "samp",
        "small",
        "span",
        "strong",
        "sub",
        "sup",
        "time",
        "tt",
        "u",
        "var",
        "wbr",
    }
)


@dataclass(frozen=True, slots=True)
class NewsBlock:
    """Plain text evidence; the ID is stable within an immutable article revision."""

    id: str
    kind: BlockKind
    text: str


@dataclass(frozen=True, slots=True)
class ExtractionLimits:
    """Caller-injected work bounds; exceeding one refuses instead of cutting evidence."""

    max_input_bytes: int = NEWS_HTTP_MAX_BYTES_DEFAULT
    max_text_bytes: int = NEWS_TEXT_MAX_BYTES_DEFAULT
    max_nodes: int = NEWS_PARSE_MAX_NODES_DEFAULT


@dataclass(frozen=True, slots=True)
class ExtractedArticle:
    """Only an accepted whole extraction carries blocks to later translation."""

    complete: bool
    blocks: tuple[NewsBlock, ...] = ()
    reason: ExtractionRefusal | None = None
    images: tuple[ImageCandidate, ...] = ()


@dataclass(frozen=True, slots=True)
class ImageCandidate:
    """A possible illustration, never permission to fetch or render a remote image."""

    url: str
    alt: str


def _is_hidden(element: HtmlElement) -> bool:
    style = "".join((element.get("style") or "").lower().split())
    return (
        "hidden" in element.attrib
        or (element.get("aria-hidden") or "").lower() == "true"
        or "display:none" in style
        or "visibility:hidden" in style
    )


def parse_tree(content: str) -> HtmlElement | None:
    """Parse HTML without network access; reject fatal recovery which may discard content."""
    if not content.strip():
        return None
    parser = lxml_html.HTMLParser(no_network=True, huge_tree=False)
    try:
        tree = lxml_html.fromstring(content, parser=parser)
    except etree.ParserError, etree.XMLSyntaxError, ValueError:
        return None
    # libxml may recover by dropping a deeply nested tail; that cannot be called complete.
    if any(entry.level_name == "FATAL" for entry in parser.error_log):
        return None
    return tree


def visible_tree(content: str) -> HtmlElement | None:
    """Parse bounded markup and remove non-reading elements and explicitly hidden subtrees."""
    tree = parse_tree(content)
    return _remove_unread(tree) if tree is not None else None


def _remove_unread(tree: HtmlElement) -> HtmlElement | None:
    for element in list(tree.iter()):
        if not isinstance(element.tag, str):
            continue
        if element.tag.lower() in _UNREAD or _is_hidden(element):
            if element is tree:
                return None
            element.drop_tree()
    return tree


def plain_text(value: str, *, markup: bool = True) -> str:
    """Normalize visible words without a length cut; plain-text angle brackets stay literal."""
    tree = visible_tree(value) if markup else None
    text = _visible_words(tree) if tree is not None else ("" if markup else value)
    clean = "".join(char if ord(char) >= 32 or char in "\n\t" else " " for char in text)
    return " ".join(clean.split())


def _visible_words(element: HtmlElement) -> str:
    """Preserve inline punctuation while separating structural block boundaries."""
    parts = [element.text or ""]
    for child in element:
        if not isinstance(child.tag, str):
            parts.append(child.tail or "")
            continue
        block = child.tag in _BLOCK_KINDS or child.tag in {"div", "ul", "ol", "br", "tr", "td"}
        if block:
            parts.append(" ")
        parts.append(_visible_words(child))
        if block:
            parts.append(" ")
        parts.append(child.tail or "")
    return "".join(parts)


def _paragraph_chars(element: HtmlElement) -> int:
    """Characters of the paragraphs an element holds: where an article's text stands."""
    return sum(len(" ".join(paragraph.text_content().split())) for paragraph in element.iter("p"))


def _holds_title(tree: HtmlElement, element: HtmlElement) -> bool:
    """Whether the element holds the page's one and only <h1>."""
    titles = list(tree.iter("h1"))
    return len(titles) == 1 and (titles[0] is element or element in titles[0].iterancestors())


def _designated_article(tree: HtmlElement, articles: list[HtmlElement]) -> HtmlElement | None:
    """Of several top-level articles, the one the page's structure designates, or none.

    Teaser cards are <article> elements too. The page's article holds more than half of the
    paragraph text they hold between them; failing that, it is the only one holding the
    page's title, with paragraphs of its own. Measured on 56 real pages (2026-12-13): every
    page refused for several articles was resolved this way but a video page with no text.
    """
    counts = [_paragraph_chars(article) for article in articles]
    total = sum(counts)
    for article, chars in zip(articles, counts, strict=True):
        if chars * 2 > total:
            return article
    holders = [article for article in articles if _holds_title(tree, article)]
    if len(holders) == 1 and _paragraph_chars(holders[0]) > 0:
        return holders[0]
    return None


def _is_the_page_article(tree: HtmlElement, article: HtmlElement) -> bool:
    """An article stands for the page when it holds its title or most of its paragraph text.

    A lone side card (a live page's context box) is no article of the page: taking it would
    publish a fragment as the whole text.
    """
    if _holds_title(tree, article):
        return True
    page = _paragraph_chars(tree)
    return page == 0 or _paragraph_chars(article) * 2 > page


def _article_root(tree: HtmlElement) -> tuple[HtmlElement | None, ExtractionRefusal | None]:
    articles = [
        element
        for element in tree.iter("article")
        if not any(parent.tag == "article" for parent in element.iterancestors())
    ]
    if articles:
        root = articles[0] if len(articles) == 1 else _designated_article(tree, articles)
        if root is None or not _is_the_page_article(tree, root):
            return None, "ambiguous_article"
        return root, None
    # Existing readability dependency for ordinary editorial pages lacking <article>.
    # The source record still says "extracted"; this cannot establish publisher rights.
    try:
        summary = Document(etree.tostring(tree, encoding="unicode")).summary(html_partial=True)
    except Unparseable:
        return None, "no_article"
    candidate = visible_tree(summary)
    if candidate is None or next(candidate.iter("p"), None) is None:
        return None, "no_article"
    return candidate, None


def _is_phrasing(element: HtmlElement) -> bool:
    """Whether an element's words continue the sentence around it: phrasing, holding no block."""
    return element.tag in _PHRASING and all(
        not isinstance(inner.tag, str) or inner.tag in _PHRASING
        for inner in element.iterdescendants()
    )


def _blocks(root: HtmlElement) -> tuple[NewsBlock, ...]:
    """The article's blocks in reading order; words set inline in a container are one paragraph.

    A container's own text, its phrasing children and their tails form a run, closed by the
    next block or structural element: a sentence holding a link is never cut at the link.
    """
    result: list[NewsBlock] = []
    run: list[str] = []

    def emit(value: str, kind: BlockKind) -> None:
        text = plain_text(value, markup=False)
        if text:
            digest = hashlib.sha256(f"{len(result)}:{kind}:{text}".encode()).hexdigest()
            result.append(NewsBlock(id=digest, kind=kind, text=text))

    def close_run() -> None:
        emit("".join(run), "paragraph")
        run.clear()

    def visit(element: HtmlElement) -> None:
        kind = _BLOCK_KINDS.get(element.tag) if isinstance(element.tag, str) else None
        if kind is not None:
            close_run()
            emit(_visible_words(element), kind)
            return
        run.append(element.text or "")
        for child in element:
            if not isinstance(child.tag, str):
                pass  # a comment: only its tail is read
            elif _is_phrasing(child):
                run.append(_visible_words(child))
            else:
                close_run()
                visit(child)
                close_run()
            run.append(child.tail or "")

    visit(root)
    close_run()
    return tuple(result)


def extract_article_blocks(
    content: bytes, *, charset: str | None, limits: ExtractionLimits, source_url: str = ""
) -> ExtractedArticle:
    """Extract an entire bounded article on a worker thread.

    Args:
        content: Already bounded public response bytes.
        charset: HTTP charset, or None to sniff the page.
        limits: Input, normalized text and tree work ceilings.
        source_url: Final validated page URL, resolving candidate illustrations only.

    Returns:
        Complete ordered evidence, or an explicit refusal with no partial body.
    """
    if len(content) > limits.max_input_bytes:
        return ExtractedArticle(False, reason="too_large")
    decoded = decode_page_checked(content, charset)
    if not decoded.lossless:
        return ExtractedArticle(False, reason="invalid_encoding")
    tree = parse_tree(decoded.text)
    if tree is None:
        return ExtractedArticle(False, reason="no_article")
    if sum(1 for _ in tree.iter()) > limits.max_nodes:
        return ExtractedArticle(False, reason="too_complex")
    if declares_restricted_article(tree):
        return ExtractedArticle(False, reason="restricted")
    tree = _remove_unread(tree)
    if tree is None:
        return ExtractedArticle(False, reason="no_article")
    root, reason = _article_root(tree)
    if root is None:
        return ExtractedArticle(False, reason=reason)
    blocks = _blocks(root)
    if sum(len(block.text.encode()) for block in blocks) > limits.max_text_bytes:
        return ExtractedArticle(False, reason="too_large")
    return ExtractedArticle(
        bool(blocks),
        blocks,
        None if blocks else "no_article",
        image_candidates(root, source_url) if blocks else (),
    )


def image_candidates(root: HtmlElement, source_url: str) -> tuple[ImageCandidate, ...]:
    """Read bounded image references from an already bounded, parsed visible tree."""
    candidates: dict[str, ImageCandidate] = {}
    for element in root.iter("img"):
        url = public_reference(element.get("src") or "", source_url)
        if url is not None:
            candidates.setdefault(
                url, ImageCandidate(url, plain_text(element.get("alt") or "", markup=False))
            )
        if len(candidates) >= NEWS_IMAGE_CANDIDATES_MAX:
            break
    return tuple(candidates.values())
