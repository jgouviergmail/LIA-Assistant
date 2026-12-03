"""HTML → text, once, for every e-mail provider (ADR-287).

Three readers used to turn a message body into text three ways: the Gmail
client's :class:`HTMLToTextConverter` (paragraphs, lists and links kept), a
regex in the IMAP normaliser (every paragraph and link lost), and the agent
formatter converting Graph bodies LATE, after the raw HTML had already
travelled through the registry. A model reasoning over e-mails needs the
same text whatever the mailbox, so the conversion lives here, at the client
boundary, and the normalisers all call it.

Four doors:

- :func:`html_to_text` — the body: structure kept (paragraphs, ``<br>``, list
  bullets, headers), ``<style>`` / ``<script>`` dropped, links kept as
  ``text [link](url)`` behind a technical label (ADR-256: what a model reads
  is English), long standalone urls shortened the same way;
- :func:`shown_words` — what a reader of a message reads: the words its layout
  shows, its text part only when the layout holds none (amendment 2026-11-15);
- :func:`links_for_people` — the technical label turned back into an address
  a person reads, for any text that leaves in a mail (a quoted original);
- :func:`link_hosts` — each link reduced to where it leads, for a model that
  JUDGES a message under a budget (the inbox analysis, the digest);
- :func:`strip_html_to_line` — a snippet: one line, entities decoded, a
  preheader's invisible padding dropped, whitespace collapsed, capped. Gmail's
  own preview goes through it too: it arrives HTML-escaped.
"""

from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit

import structlog

from src.core.constants import (
    EMAIL_HTML_TEXT_MAX_CHARS,
    EMAILS_URL_SHORTEN_THRESHOLD_DEFAULT,
    HTML_TEXT_LINK_LABEL,
)
from src.core.markup_detection import looks_like_html

logger = structlog.get_logger(__name__)

_HTML_TAG_RE = re.compile(r"<[^<>]+>")
_LINK_OPENER = rf"\[{re.escape(HTML_TEXT_LINK_LABEL)}\]\("
#: A link already written is matched whole, so nothing inside it is written again. Its
#: address stops at the next opener: a text of openers then fails each one there, in
#: linear time (ADR-326), where « anything but a closing parenthesis » rescans.
_WRITTEN_LINK_OR_BARE_URL = re.compile(
    rf"{_LINK_OPENER}(?:(?!{_LINK_OPENER})[^\s)])*\)|https?://[^\s<>\"'\)]+"
)
_WRITTEN_LINK = re.compile(rf"{_LINK_OPENER}((?:(?!{_LINK_OPENER})[^\s)])*)\)")
_BLOCK_TAGS = frozenset({"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"})
_IGNORED_TAGS = frozenset({"style", "script"})
_INLINE_PUNCTUATION = ".,;:!?'\")]}—"
#: Characters that draw nothing and pad a mail's preview (``strip_html_to_line``):
#: combining grapheme joiner, zero width space and non-joiner, word joiner,
#: byte order mark, soft hyphen. The zero width JOINER is not one of them — it
#: holds emoji sequences together.
_INVISIBLE_PADDING = "\u034f\u200b\u200c\u2060\ufeff\u00ad"


class HTMLToTextConverter(HTMLParser):
    """Convert HTML to readable plain text.

    Preserves important structure:
    - Paragraphs: adds newlines around block elements
    - Line breaks: converts <br> to a newline
    - Links: converts <a href="url">text</a> to "text [link](url)"
    - Lists: adds a bullet for <li> items
    - Ignores: <style>, <script> content

    Example:
        >>> converter = HTMLToTextConverter()
        >>> converter.feed("<p>Hello <b>world</b>!</p><p>Second paragraph.</p>")
        >>> converter.get_text()
        'Hello world!\\n\\nSecond paragraph.'
    """

    def __init__(self, url_shorten_threshold: int = EMAILS_URL_SHORTEN_THRESHOLD_DEFAULT) -> None:
        """Initialize the parser.

        Args:
            url_shorten_threshold: Standalone urls longer than this are
                shortened to ``[link](url)``.
        """
        super().__init__()
        self.text_parts: list[str] = []
        self.ignore_content = False
        self.current_link_url: str | None = None
        self.url_shorten_threshold = url_shorten_threshold

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Handle opening HTML tags."""
        if tag in _BLOCK_TAGS or tag == "br":
            self.text_parts.append("\n")
        elif tag == "li":
            self.text_parts.append("\n• ")
        elif tag == "a":
            for attr_name, attr_value in attrs:
                if attr_name == "href" and attr_value:
                    self.current_link_url = attr_value
                    break
        elif tag in _IGNORED_TAGS:
            self.ignore_content = True

    def handle_endtag(self, tag: str) -> None:
        """Handle closing HTML tags."""
        if tag in _BLOCK_TAGS:
            self.text_parts.append("\n")
        elif tag == "a":
            if self.current_link_url:
                self.text_parts.append(f" [{HTML_TEXT_LINK_LABEL}]({self.current_link_url})")
                self.current_link_url = None
        elif tag in _IGNORED_TAGS:
            self.ignore_content = False

    def handle_data(self, data: str) -> None:
        """Handle text content."""
        if self.ignore_content or not data.strip():
            return
        normalized = " ".join(data.split())
        if not normalized:
            return
        # "This is <b>bold</b> text" must read "This is bold text", never "This isbold text".
        if self.text_parts:
            last_part = self.text_parts[-1]
            if (
                last_part
                and not last_part[-1].isspace()
                and not last_part.endswith("\n")
                and normalized[0] not in _INLINE_PUNCTUATION
            ):
                self.text_parts.append(" ")
        self.text_parts.append(normalized)

    def get_text(self) -> str:
        """Get the extracted plain text with normalized whitespace.

        Returns:
            Cleaned text: standalone urls longer than the threshold become
            ``[link](url)``, runs of blank lines collapse to one, every line
            is stripped, leading and trailing blank lines are removed.
        """
        text = "".join(self.text_parts)
        threshold = self.url_shorten_threshold

        def replace_long_url(match: re.Match[str]) -> str:
            url = match.group(0)
            if url.startswith("[") or len(url) <= threshold:
                return url
            return f"[{HTML_TEXT_LINK_LABEL}]({url})"

        text = _WRITTEN_LINK_OR_BARE_URL.sub(replace_long_url, text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        lines = [line.strip() for line in text.split("\n")]
        while lines and not lines[0]:
            lines.pop(0)
        while lines and not lines[-1]:
            lines.pop()
        return "\n".join(lines)


def html_to_text(html: str, *, url_shorten_threshold: int | None = None) -> str:
    """Convert an HTML body to readable text (the body door).

    Args:
        html: The HTML body.
        url_shorten_threshold: Standalone urls longer than this become
            ``[link](url)``; the configured ``emails_url_shorten_threshold``
            when omitted.

    Returns:
        The text; on a parser failure, the tags stripped and entities decoded.
    """
    if not html:
        return ""
    if url_shorten_threshold is None:
        from src.core.config import settings

        url_shorten_threshold = settings.emails_url_shorten_threshold
    converter = HTMLToTextConverter(url_shorten_threshold=url_shorten_threshold)
    try:
        converter.feed(html)
        return converter.get_text()
    except Exception as exc:
        # html.parser raises on a handful of malformed inputs; a body is never
        # lost to its parser, so the tags are stripped instead. The markup is
        # third-party content: only the failure's type is logged.
        logger.debug("html_to_text_parser_failed", error_type=type(exc).__name__)
        return unescape(_HTML_TAG_RE.sub(" ", html)).strip()


def shown_words(text: str, html: str | None) -> str:
    """What a reader of a message reads: the words its reader shows (the reading door).

    Every reader of LIA draws a message in its layout when it has one — the Tools, the chat's
    card (ADR-369, ADR-332) — so a model reads that layout: its HTML turned to text, cut at
    ``EMAIL_HTML_TEXT_MAX_CHARS`` before it is parsed. The text part a sender wrote beside it
    can say nothing of what the layout shows (measured in production on 2026-11-14: an event
    asked of an invitation read a nearly empty body and found nothing), so it stands in only
    when the layout holds no words; turned to text too when it is markup sent as text.

    Parsing is CPU work: a caller on the event loop calls this door off it.

    Args:
        text: The message's text part, as the mailbox gave it.
        html: Its layout, or None when it has none.

    Returns:
        The text of the layout when it holds words; else ``text``, read as text.
    """
    if html:
        words = html_to_text(html[:EMAIL_HTML_TEXT_MAX_CHARS])
        if words.strip():
            return words
    if looks_like_html(text):
        return html_to_text(text[:EMAIL_HTML_TEXT_MAX_CHARS])
    return text


def links_for_people(text: str) -> str:
    """The model's link labels written as a person reads an address: ``<url>``.

    A body read off a layout carries ``text [link](url)`` (ADR-256: what a model reads is
    technical English). Text that leaves in a mail — an original quoted under a reply or a
    forward — is read by people, who write an address between angle brackets.
    """
    return _WRITTEN_LINK.sub(r"<\1>", text)


def _host_of(address: str) -> str:
    """Where an address leads: its host, lowercased; empty for one that names none."""
    try:
        return urlsplit(address).hostname or ""
    except ValueError:
        # A malformed bracketed host (« http://[::1 »): it leads nowhere a reader can name.
        return ""


def _hosted_link(match: re.Match[str]) -> str:
    """One link label, its address reduced to its host (its label alone when none)."""
    host = _host_of(match.group(1))
    return f"[{HTML_TEXT_LINK_LABEL}]({host})" if host else f"[{HTML_TEXT_LINK_LABEL}]"


def link_hosts(text: str) -> str:
    """The model's link labels reduced to where they lead: ``text [link](host)``.

    A model that JUDGES a message — what it is, what it asks, the money and the dates it
    states — needs where a link leads, never its address: a mailing's tracking addresses run
    to hundreds of characters each and filled the budget a mail is read under. Measured on
    2026-12-03 on a phone bill: 18 links, the longest 835 characters, and the line stating
    the amount, 1 638 characters in, was left out of a 600-token read — the analysis then
    wrote that the mail gave no amount. Text a person reads keeps its addresses
    (:func:`links_for_people`); a link naming no host keeps its label alone.

    Args:
        text: A body as the reading door wrote it (``text [link](url)``).

    Returns:
        The text, each link's address reduced to its host.
    """
    return _WRITTEN_LINK.sub(_hosted_link, text)


def strip_html_to_line(html: str, *, max_length: int) -> str:
    """Flatten HTML to one capped line (the snippet door).

    A newsletter pads its preview with characters that draw nothing, spaced
    out (measured 2026-10-22 over forty Gmail previews: 187 ZERO WIDTH
    NON-JOINER, 84 COMBINING GRAPHEME JOINER, one BYTE ORDER MARK) — kept, they
    read as a long blank stretch in the middle of the line. A run made of them
    alone is dropped; a word written with one inside it (a Persian non-joiner)
    is left as written.

    Args:
        html: The HTML (or plain text) to flatten.
        max_length: Characters kept.

    Returns:
        Tags removed, entities decoded, padding dropped, whitespace collapsed, capped.
    """
    text = unescape(_HTML_TAG_RE.sub(" ", html))
    words = (word for word in text.split() if word.strip(_INVISIBLE_PADDING))
    return " ".join(words)[:max_length]


__all__ = [
    "HTMLToTextConverter",
    "html_to_text",
    "link_hosts",
    "links_for_people",
    "shown_words",
    "strip_html_to_line",
]
