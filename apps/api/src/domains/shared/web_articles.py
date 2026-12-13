"""A web article's text, address and identity, as every reader of the web stores them.

What a feed, a search result or a page says about an article is written by many
hands and wrong somewhere: markup inside a summary, a relative link, tracking
parameters, a control character. These pure helpers turn it into bounded plain
text with a stable identity:

- :func:`plain_text` — one line of plain text, bounded at a word boundary;
- :func:`canonical_url` — an absolute web address without tracking parameters;
- :func:`fingerprint` — the same STORY under two outlets' punctuation, case and
  accents (a hint to group coverage, never a reason to drop anything alone).

One implementation for the radio's newsroom and the interests' stories: an article
filed by one and told by the other is the same article.
"""

from __future__ import annotations

import html
import re
import unicodedata
from typing import Final
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

#: Bounds of what an article may carry into a store.
TITLE_MAX_CHARS: Final[int] = 300
SUMMARY_MAX_CHARS: Final[int] = 1500
OUTLET_MAX_CHARS: Final[int] = 160
#: The longest address kept, in bytes: a longer one is no article's.
URL_MAX_BYTES: Final[int] = 2048

# A '<' in prose cannot consume the next tag (and repeated openers must
# remain linear). Decode references only AFTER stripping real markup.
_TAG_RE: Final[re.Pattern[str]] = re.compile(r"<[A-Za-z/!][^<>]*>")
#: Every control character (C0, DEL, C1) read as a space: PostgreSQL refuses NUL
#: in a text, and no reader wants the others — one of them in one item would
#: make a whole batch of stories one the database refuses.
CONTROL_CHARACTERS: Final[dict[int, str]] = dict.fromkeys((*range(0x20), *range(0x7F, 0xA0)), " ")
_WS_RE: Final[re.Pattern[str]] = re.compile(r"\s+")
#: Query parameters that only say where a click came from.
_TRACKING_PREFIXES: Final[tuple[str, ...]] = ("utm_", "at_", "fbclid", "gclid", "mc_")


def plain_text(value: str, limit: int) -> str:
    """HTML to one line of plain text, unescaped, bounded at a word boundary.

    Args:
        value: Raw text (may hold tags and entities).
        limit: Maximum characters.

    Returns:
        The text, ending in an ellipsis when it was cut.
    """
    unescaped = html.unescape(_TAG_RE.sub(" ", value)).translate(CONTROL_CHARACTERS)
    text = _WS_RE.sub(" ", unescaped).strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "…"


def canonical_url(link: str, base: str) -> str | None:
    """An absolute http(s) URL without tracking parameters or fragment.

    Args:
        link: The article's link (may be relative).
        base: The address to resolve a relative link against.

    Returns:
        The canonical URL, or ``None`` when it is not a web URL (a control
        character included: no request can carry it) or is longer
        than a store keeps (:data:`URL_MAX_BYTES`).
    """
    absolute = urljoin(base, link.strip())
    parts = urlsplit(absolute)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    query = urlencode(
        [
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if not key.lower().startswith(_TRACKING_PREFIXES)
        ]
    )
    url = urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, query, ""))
    if any(ord(char) in CONTROL_CHARACTERS for char in url):
        return None
    return url if len(url.encode("utf-8")) <= URL_MAX_BYTES else None


def fingerprint(title: str) -> str:
    """The same story under two outlets' punctuation, case and accents."""
    folded = unicodedata.normalize("NFKD", title.casefold())
    letters = "".join(c for c in folded if not unicodedata.combining(c))
    words = re.findall(r"\w+", letters)
    return " ".join(words)[:200]


__all__ = [
    "CONTROL_CHARACTERS",
    "OUTLET_MAX_CHARS",
    "SUMMARY_MAX_CHARS",
    "TITLE_MAX_CHARS",
    "URL_MAX_BYTES",
    "canonical_url",
    "fingerprint",
    "plain_text",
]
