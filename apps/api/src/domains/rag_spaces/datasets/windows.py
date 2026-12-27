"""What one transcription call reads of a document, and what a type decision sees of a set.

A transcription writes about as much as it reads, so one call reads a bounded WINDOW of a
document: a run of whole lines. A long line is wrapped first, at a space, so that every
line of the text belongs to exactly one window and the check, the windows, a repair's
listing and the lines the data keeps as written all number the same lines.

The decision of a set's record type must see every layout the set holds: the opening of
each document of a small set, of an even sample by size of a large one, its extremes
included (a short document and a long one are seldom laid out alike).

Pure: no model, no database, no setting.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Final

#: The longest a line may be. A line is what the check judges, what a repair lists and what
#: the data keeps when no record holds it: a text laid out with no line break would make one
#: of them all. Measured over 742,000 lines of indexed documents (2026-12-25): one in a
#: hundred is longer than 325 characters, one in six thousand comes near this bound.
LINE_CHARS: Final = 1000


@dataclass(frozen=True, slots=True)
class Window:
    """A run of whole lines of a document, read by one call.

    Attributes:
        first_line: The number (from 0) of its first line in the document.
        lines: Its lines, in the document's order.
    """

    first_line: int
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        """The window as the call reads it."""
        return "\n".join(self.lines)

    def holds(self, line: int) -> bool:
        """Whether a line of the document, by its number, is one of this window's."""
        return self.first_line <= line < self.first_line + len(self.lines)


def _wrapped(line: str, width: int) -> Iterator[str]:
    """A long line as pieces no longer than ``width``, cut at a space when it has one."""
    rest = line
    while len(rest) > width:
        cut = rest.rfind(" ", 0, width + 1)
        if cut <= 0:
            yield rest[:width]
            rest = rest[width:]
        else:
            yield rest[:cut]
            rest = rest[cut + 1 :]
    if rest:
        yield rest


def wrapped_lines(text: str, width: int) -> list[str]:
    """The lines of a document, none longer than a window nor than ``LINE_CHARS``.

    Args:
        text: The document's whole text.
        width: The most characters of one window.

    Returns:
        The lines, in order; none for a document with no text.
    """
    if not text.strip():
        return []
    width = min(width, LINE_CHARS)
    lines: list[str] = []
    for line in text.splitlines():
        if len(line) > width:
            lines.extend(_wrapped(line, width))
        else:
            lines.append(line)
    return lines


def windows_of(lines: Sequence[str], size: int) -> list[Window]:
    """A document's lines as the windows its transcription reads.

    Args:
        lines: The document's lines, none longer than ``size`` (``wrapped_lines``).
        size: The most characters of one window.

    Returns:
        The windows, in order: every line in exactly one.
    """
    windows: list[Window] = []
    current: list[str] = []
    # ``chars`` counts each line of the window with the break that follows it: adding a
    # line makes a text of exactly ``chars + len(line)`` characters.
    chars = first = 0
    for number, line in enumerate(lines):
        if current and chars + len(line) > size:
            windows.append(Window(first, tuple(current)))
            current, chars, first = [], 0, number
        current.append(line)
        chars += len(line) + 1
    if current:
        windows.append(Window(first, tuple(current)))
    return windows


def extracts_of(texts: Sequence[str], *, count: int, chars: int) -> list[tuple[int, str]]:
    """The openings a set's record type is decided on.

    Args:
        texts: The whole text of each document of the set.
        count: About how many documents are shown (one more when the largest is added).
        chars: The most opening characters of each.

    Returns:
        ``(whole size, opening)`` of the documents shown, smallest first: all of a small
        set, an even sample by size of a large one, its largest always.
    """
    by_size = sorted((text for text in texts if text.strip()), key=len)
    if not by_size:
        return []
    picked = by_size[:: max(1, math.ceil(len(by_size) / count))]
    if picked[-1] is not by_size[-1]:
        picked.append(by_size[-1])
    return [(len(text), text[:chars]) for text in picked]
