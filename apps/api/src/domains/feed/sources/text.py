"""A card's words (ADR-422): a title and an excerpt drawn from an item's own text.

Through the doors every surface already uses: ``markdown_to_plain_text`` flattens LIA's Markdown
and a third party's HTML, ``one_line`` folds the breaks, ``clip_on_word`` cuts on a word with
its ellipsis. A card cuts a COPY: the item stays whole in its page — except a card that is all
there is to read (a message LIA sent, a film's synopsis beside its poster), which keeps the whole
text and its paragraphs (``whole``).
"""

from __future__ import annotations

import re
from typing import Final

from src.core.text_clip import clip_on_word, one_line
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.feed.constants import (
    FEED_EXCERPT_MAX_CHARS,
    FEED_TITLE_MAX_CHARS,
    FEED_WHOLE_TEXT_MAX_CHARS,
)

#: The end of a first sentence: a closing mark, then a space.
_SENTENCE_END: Final = re.compile(r"(?<=[.!?…])\s+")
#: Between two paragraphs: a blank line.
_PARAGRAPH_BREAK: Final = re.compile(r"\n\s*\n")


def clipped(text: str | None, limit: int) -> str | None:
    """A text on one line, cut on a word to ``limit``; None when nothing is left to read."""
    flat = one_line(markdown_to_plain_text(text or "")).strip()
    return clip_on_word(flat, limit) if flat else None


def whole(text: str | None) -> str | None:
    """A text the card carries whole: flat words, its paragraphs kept, bounded against a runaway.

    Args:
        text: The item's own words, Markdown or HTML included.

    Returns:
        The paragraphs, each on one line, apart by a blank line; None when nothing is left.
    """
    flat = markdown_to_plain_text(text or "").strip()
    paragraphs = [one_line(part).strip() for part in _PARAGRAPH_BREAK.split(flat)]
    body = "\n\n".join(part for part in paragraphs if part)
    return clip_on_word(body, FEED_WHOLE_TEXT_MAX_CHARS) if body else None


def title_and_excerpt(text: str | None, *, keep_whole: bool = False) -> tuple[str, str | None]:
    """A card's title (the text's first line or first sentence) and its excerpt (the rest).

    Args:
        text: The item's own words, Markdown or HTML included.
        keep_whole: The rest is all there is to read: kept whole (``whole``), never cut short.

    Returns:
        The title (empty when there is nothing to read) and the excerpt, or None.
    """
    flat = markdown_to_plain_text(text or "").strip()
    if not flat:
        return "", None
    if keep_whole:
        return _title_and_whole(flat)
    first, _, rest = flat.partition("\n")
    if not rest:
        sentence = _SENTENCE_END.split(first, maxsplit=1)
        first, rest = sentence[0], sentence[1] if len(sentence) > 1 else ""
    return clipped(first, FEED_TITLE_MAX_CHARS) or "", clipped(rest, FEED_EXCERPT_MAX_CHARS)


def _title_and_whole(flat: str) -> tuple[str, str | None]:
    """The first sentence as the title, and every other word after it: nothing is lost — a first
    sentence too long for a title is cut there, and the text is then given whole from its start."""
    line, newline, after = flat.partition("\n")
    sentence = _SENTENCE_END.split(line, maxsplit=1)
    head = sentence[0]
    remainder = (sentence[1] if len(sentence) > 1 else "") + newline + after
    title = clipped(head, FEED_TITLE_MAX_CHARS) or ""
    fits = len(one_line(head).strip()) <= FEED_TITLE_MAX_CHARS
    return title, whole(remainder if fits else flat)
