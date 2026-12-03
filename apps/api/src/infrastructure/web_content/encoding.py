"""Decode publisher HTML once, following the browser charset supersets."""

import re
from dataclasses import dataclass
from typing import Final

from src.core.constants import PUBLIC_HTML_CHARSET_PRESCAN_BYTES

#: How far into a page its ``<meta charset>`` is looked for.
_PRESCAN_BYTES: Final[int] = PUBLIC_HTML_CHARSET_PRESCAN_BYTES
_META_CHARSET_RE: Final[re.Pattern[bytes]] = re.compile(
    rb"""<meta[^>]*?charset\s*=\s*["']?\s*([A-Za-z0-9._:-]+)""", re.I
)
#: Labels the web decodes as a larger charset than their name says.
_SUPERSETS: Final[dict[str, str]] = {
    "ascii": "cp1252",
    "us-ascii": "cp1252",
    "iso-8859-1": "cp1252",
    "latin1": "cp1252",
    "latin-1": "cp1252",
    "gb2312": "gb18030",
    "gbk": "gb18030",
}


def _meta_charset(content: bytes) -> str | None:
    match = _META_CHARSET_RE.search(content[:_PRESCAN_BYTES])
    return match.group(1).decode("ascii") if match else None


@dataclass(frozen=True, slots=True)
class DecodedPage:
    """Decoded words and evidence of whether the decoder replaced any invalid bytes."""

    text: str
    lossless: bool


def decode_page_checked(content: bytes, charset: str | None = None) -> DecodedPage:
    """Apply the shared charset policy and distinguish literal replacement glyphs from loss."""
    for label in (charset, _meta_charset(content), "utf-8"):
        if not label:
            continue
        name = label.strip().lower()
        codec = _SUPERSETS.get(name, name)
        try:
            return DecodedPage(content.decode(codec, errors="strict"), True)
        except LookupError:
            continue
        except UnicodeDecodeError:
            return DecodedPage(content.decode(codec, errors="replace"), False)
    # UTF-8 is always available; this branch protects the policy against an accidental edit.
    raise AssertionError("The page decoding policy must include UTF-8")


def decode_page(content: bytes, charset: str | None = None) -> str:
    """A page's bytes as text, decoded the way a browser would.

    Args:
        content: The page's bytes.
        charset: The charset the HTTP ``Content-Type`` declared, if any.

    Returns:
        The text (undecodable bytes replaced, never an error).
    """
    return decode_page_checked(content, charset).text
