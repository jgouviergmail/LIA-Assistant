"""A long text read under a token budget: served in parts, or as its beginning or its end.

A mail body, an attachment's text. PAGING (ADR-287) serves a part a reader asks for:
paragraphs first; a paragraph too large for a part breaks at its lines; a line too large travels
whole — the budget yields, never the sentence — and a part followed by others ends with a line
naming the next one to ask for. An EXCERPT is for a reader that must HOLD its budget, every
mail of an inbox read without anyone asking (:func:`text_head`, :func:`text_tail`): filled from
its own edge with whole paragraphs, then the piece of the next one that fits, cut at a word when
the text has words — to the token, however large a line.

Here, in ``core``, because readers on both sides of the agents layer read a body: the
assistant's mail tools and the inbox analysis, which the assistant's own tools read — the
analysis importing the agents package would close a runtime import cycle (F009). Tokens are
counted as external data is (``count_external_tokens``): a body is data, and a word shaped
like a model's special token is counted, never refused.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Final

from src.core.token_budget import count_external_tokens

_PARAGRAPH_SEPARATOR: Final = "\n\n"
_LINE_SEPARATOR: Final = "\n"
#: How a part followed by others ends (the agents' mail tools quote its shape).
CONTINUED_PREFIX: Final = "\n[continued:"
#: No token spans more characters than this: the window a cut searches and the length past
#: which a text is known to exceed a budget uncounted — never the answer, which is counted.
_CHARS_PER_TOKEN_MAX: Final = 64
#: A cut moves to a word boundary only within the last fifth of what it keeps: a text with no
#: spaces (Chinese, a long identifier) is cut where its budget ends.
_WORD_SEARCH_SHARE: Final = 5
#: Fewer tokens than this left after whole paragraphs: no piece of the next one is worth it.
_FILL_MIN_TOKENS: Final = 8
_SPACE: Final = re.compile(r"\s")


def _chunks_under(pieces: list[str], separator: str, budget: int) -> list[str]:
    """Group consecutive ``pieces`` under ``budget`` tokens each, joined by ``separator``.

    A piece that alone exceeds the budget becomes its own chunk, whole.
    """
    chunks: list[str] = []
    current: list[str] = []
    used = 0
    for piece in pieces:
        cost = count_external_tokens(piece)
        if current and used + cost > budget:
            chunks.append(separator.join(current))
            current, used = [], 0
        current.append(piece)
        used += cost
    if current:
        chunks.append(separator.join(current))
    return chunks


def _split_body(body: str, part_tokens: int) -> list[str]:
    """Paragraphs first; a paragraph too large for a part breaks at its lines;
    a line too large travels whole — the budget yields, never the sentence."""
    pieces: list[str] = []
    for paragraph in body.split(_PARAGRAPH_SEPARATOR):
        if count_external_tokens(paragraph) <= part_tokens:
            pieces.append(paragraph)
            continue
        pieces.extend(_chunks_under(paragraph.split(_LINE_SEPARATOR), _LINE_SEPARATOR, part_tokens))
    return _chunks_under(pieces, _PARAGRAPH_SEPARATOR, part_tokens)


def paginate_body(body: str, *, part: int, part_tokens: int) -> tuple[str, int]:
    """Serve one part of a long body and say how many parts there are.

    Args:
        body: The clean text body.
        part: The 1-based part wanted; clamped into ``[1, total]``.
        part_tokens: Tokens one part may hold.

    Returns:
        ``(text, total_parts)``. When more parts follow, ``text`` ends with a
        continuation line naming the next ``part`` to pass.
    """
    if not body:
        return "", 1
    parts = _split_body(body, part_tokens)
    total = len(parts)
    index = min(max(part, 1), total)
    text = parts[index - 1]
    if index < total:
        text = f"{text}{CONTINUED_PREFIX} part {index}/{total}; pass part={index + 1} for the next one]"
    return text, total


def within_budget(text: str, tokens: int) -> bool:
    """Whether a text is counted within ``tokens``; one too long for any count is not counted."""
    return len(text) <= tokens * _CHARS_PER_TOKEN_MAX and count_external_tokens(text) <= tokens


def _cut_head(text: str, tokens: int) -> str:
    """The longest beginning of ``text`` counted within ``tokens``, ending after a word."""
    if within_budget(text, tokens):
        return text
    low, high = 0, min(len(text), tokens * _CHARS_PER_TOKEN_MAX)
    while low < high:
        middle = (low + high + 1) // 2
        if count_external_tokens(text[:middle]) <= tokens:
            low = middle
        else:
            high = middle - 1
    kept = text[:low]
    if not kept or text[low].isspace():
        return kept.rstrip()
    last_space = max((match.start() for match in _SPACE.finditer(kept)), default=-1)
    if last_space >= len(kept) - len(kept) // _WORD_SEARCH_SHARE:
        return kept[:last_space].rstrip()
    return kept


def _cut_tail(text: str, tokens: int) -> str:
    """The longest end of ``text`` counted within ``tokens``, starting at a word."""
    if within_budget(text, tokens):
        return text
    low, high = max(len(text) - tokens * _CHARS_PER_TOKEN_MAX, 0), len(text)
    while low < high:
        middle = (low + high) // 2
        if count_external_tokens(text[middle:]) <= tokens:
            high = middle
        else:
            low = middle + 1
    kept = text[low:]
    if not kept or text[low - 1].isspace():
        return kept.lstrip()
    first_space = _SPACE.search(kept)
    if first_space is not None and first_space.start() < len(kept) // _WORD_SEARCH_SHARE:
        return kept[first_space.start() :].lstrip()
    return kept


def _counted_within(text: str, tokens: int) -> int | None:
    """``text``'s count when within ``tokens``, else None — a text too long is never counted."""
    if len(text) > tokens * _CHARS_PER_TOKEN_MAX:
        return None
    counted = count_external_tokens(text)
    return counted if counted <= tokens else None


def _fill(paragraphs: Sequence[str], tokens: int, cut: Callable[[str, int], str]) -> list[str]:
    """Whole paragraphs in the order given within ``tokens``, then what ``cut`` keeps of the next.

    Only what may still fit is counted: a giant paragraph past the budget costs no full count.
    """
    joint = count_external_tokens(_PARAGRAPH_SEPARATOR)
    kept: list[str] = []
    used = 0
    for paragraph in paragraphs:
        room = tokens - used - (joint if kept else 0)
        cost = _counted_within(paragraph, room)
        if cost is not None:
            kept.append(paragraph)
            used = tokens - room + cost
            continue
        if room >= _FILL_MIN_TOKENS or not kept:
            piece = cut(paragraph, max(room, 1))
            if piece:
                kept.append(piece)
        break
    return kept


def text_head(text: str, tokens: int) -> str:
    """A text's beginning within ``tokens``: whole paragraphs, then what fits of the next.

    Args:
        text: The text.
        tokens: Tokens the beginning may hold.

    Returns:
        ``text`` itself when it fits; else its beginning, counted within ``tokens``.
    """
    if within_budget(text, tokens):
        return text
    kept = _fill(text.split(_PARAGRAPH_SEPARATOR), tokens, _cut_head)
    return _cut_head(_PARAGRAPH_SEPARATOR.join(kept), tokens)


def text_tail(text: str, tokens: int) -> str:
    """A text's end within ``tokens``: whole paragraphs from the end, then what fits before.

    Args:
        text: The text.
        tokens: Tokens the end may hold.

    Returns:
        ``text`` itself when it fits; else its end, counted within ``tokens``.
    """
    if within_budget(text, tokens):
        return text
    kept = _fill(text.split(_PARAGRAPH_SEPARATOR)[::-1], tokens, _cut_tail)
    return _cut_tail(_PARAGRAPH_SEPARATOR.join(reversed(kept)), tokens)


__all__ = ["CONTINUED_PREFIX", "paginate_body", "text_head", "text_tail", "within_budget"]
