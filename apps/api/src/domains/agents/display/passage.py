"""A stored message as the plain text a model reads, cut to a width.

One reading for every door that hands a model something said earlier — the
conversation search's passages and the exchanges a turn recalls (ADR-417): the
message flattened by the one door that turns Markdown or a card into plain text
(``markdown_to_plain_text``, which only ever shortens), its whitespace collapsed,
cut around the first word found of those searched or at its beginning, a cut
ending on an ellipsis so that it is always said.
"""

from __future__ import annotations

from src.core.sql_search import search_words
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.shared.text_normalization import normalize_search_text

_ELLIPSIS = "…"


def _first_word_found(text: str, needle: str) -> tuple[int, int] | None:
    """Where the first searched word ``text`` holds begins, and how long that word is.

    A search reads every word in any order (``core.sql_search``), so the words of
    ``needle`` are rarely side by side: each is looked for, and the earliest wins.
    The text is folded character by character, each folded character remembering
    the original one it came from, so a match found in the folded text points
    back into the text itself — whatever folding changed in its length.
    """
    words = [folded for word in search_words(needle) if (folded := normalize_search_text(word))]
    if not words:
        return None
    folded_text: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        for part in normalize_search_text(char):
            folded_text.append(part)
            origin.append(index)
    whole = "".join(folded_text)
    found = [(at, len(word)) for word in words if (at := whole.find(word)) >= 0]
    if not found:
        return None
    at, length = min(found)
    return origin[at], length


def passage_excerpt(content: str, needle: str, width: int) -> str:
    """A message as plain text, cut to ``width`` characters around the words.

    Args:
        content: The message as stored (Markdown, or the HTML of a card).
        needle: The words searched; empty when none were.
        width: The most characters of the message kept, ellipses aside.

    Returns:
        The whole message when it fits; otherwise the window around the first of
        the words it holds, or its beginning when there are none or they cannot be
        located in the flattened text (a match inside markup).
    """
    text = " ".join(markdown_to_plain_text(content).split())
    if len(text) <= width:
        return text
    found = _first_word_found(text, needle)
    if found is None:
        return text[: width - 1] + _ELLIPSIS
    start, length = found
    begin = max(0, min(start - max(0, (width - length) // 2), len(text) - width))
    end = begin + width
    return (_ELLIPSIS if begin else "") + text[begin:end] + (_ELLIPSIS if end < len(text) else "")


__all__ = ["passage_excerpt"]
