"""A stored message as the plain text a model reads, cut to a width.

One reading for every door that hands a model something said earlier — the
conversation search's passages and the exchanges a turn recalls (ADR-417): the
message flattened by the one door that turns Markdown or a card into plain text
(``markdown_to_plain_text``, which only ever shortens), its whitespace collapsed,
cut around the words that were searched or at its beginning, a cut ending on an
ellipsis so that it is always said.
"""

from __future__ import annotations

from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.shared.text_normalization import normalize_search_text

_ELLIPSIS = "…"


def _match_start(text: str, needle: str) -> int | None:
    """Where the words begin in ``text``, read as the history search reads them.

    The text is folded character by character, each folded character remembering
    the original one it came from, so a match found in the folded text points
    back into the text itself — whatever folding changed in its length.
    """
    folded_needle = normalize_search_text(needle)
    if not folded_needle:
        return None
    folded: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        for part in normalize_search_text(char):
            folded.append(part)
            origin.append(index)
    at = "".join(folded).find(folded_needle)
    return origin[at] if at >= 0 else None


def passage_excerpt(content: str, needle: str, width: int) -> str:
    """A message as plain text, cut to ``width`` characters around the words.

    Args:
        content: The message as stored (Markdown, or the HTML of a card).
        needle: The words searched; empty when none were.
        width: The most characters of the message kept, ellipses aside.

    Returns:
        The whole message when it fits; otherwise the window around the first
        place the words appear, or its beginning when there are none or they
        cannot be located in the flattened text (a match inside markup).
    """
    text = " ".join(markdown_to_plain_text(content).split())
    if len(text) <= width:
        return text
    start = _match_start(text, needle)
    if start is None:
        return text[: width - 1] + _ELLIPSIS
    begin = max(0, min(start - max(0, (width - len(needle)) // 2), len(text) - width))
    end = begin + width
    return (_ELLIPSIS if begin else "") + text[begin:end] + (_ELLIPSIS if end < len(text) else "")


__all__ = ["passage_excerpt"]
