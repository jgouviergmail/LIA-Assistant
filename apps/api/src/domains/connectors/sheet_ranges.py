"""Cells of a sheet named in A1 notation, read with no I/O (ADR-369, ADR-132).

ONE reader for every road that names cells. The OneDrive client addresses Graph with it; a
spreadsheet write, drafted by its tool or edited on its card, is held by it to the rule both
providers apply: a rectangle holds its values or refuses them, one cell names where they
start. What it cannot read (a column, a named range) it does not judge: the provider does.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

#: A cell, or a rectangle of cells: an address travels in a path, so nothing else passes.
_ADDRESS: Final = re.compile(
    r"([A-Za-z]{1,3})([1-9][0-9]{0,6})(?::([A-Za-z]{1,3})([1-9][0-9]{0,6}))?"
)
_ALPHABET: Final = 26


def column_number(letters: str) -> int:
    """The column ``letters`` name, counted from 1 (``A`` is 1, ``AA`` is 27)."""
    number = 0
    for letter in letters.upper():
        number = number * _ALPHABET + ord(letter) - ord("A") + 1
    return number


def column_letters(number: int) -> str:
    """The letters of the column counted ``number`` from 1."""
    letters = ""
    while number:
        number, rest = divmod(number - 1, _ALPHABET)
        letters = chr(ord("A") + rest) + letters
    return letters


def width(values: Sequence[Sequence[str]]) -> int:
    """The cells of the widest row."""
    return max((len(row) for row in values), default=0)


@dataclass(frozen=True, slots=True)
class Cells:
    """Where values go: their first cell, and the rectangle bounding them when one is named."""

    column: int
    row: int
    columns: int | None = None
    rows: int | None = None

    def holds(self, values: Sequence[Sequence[str]]) -> bool:
        """Whether ``values`` fit: one cell holds any rows written from it, a rectangle its size.

        Args:
            values: The rows, each a list of cells.

        Returns:
            True when no row and no cell falls outside the cells named.
        """
        if self.columns is None or self.rows is None:
            return True
        return len(values) <= self.rows and width(values) <= self.columns


def cells(a1_range: str) -> Cells | None:
    """The cells ``a1_range`` names.

    Args:
        a1_range: A cell (``B2``) or a rectangle (``B2:C3``), without the sheet.

    Returns:
        The cells, or None when the text names no plain cell or rectangle — a rectangle
        named from another corner than its first cell included: where it starts is unsaid.
    """
    match = _ADDRESS.fullmatch(a1_range)
    if match is None:
        return None
    first_letters, first_row, last_letters, last_row = match.groups()
    column, row = column_number(first_letters), int(first_row)
    if last_letters is None:
        return Cells(column=column, row=row)
    columns, rows = column_number(last_letters) - column + 1, int(last_row) - row + 1
    if columns < 1 or rows < 1:
        return None
    return Cells(column=column, row=row, columns=columns, rows=rows)


def overflows(a1_range: str, values: Sequence[Sequence[str]]) -> bool:
    """Whether ``a1_range`` is a rectangle ``values`` do not fit in.

    Args:
        a1_range: The cells named, without the sheet.
        values: The rows, each a list of cells.

    Returns:
        True for a rectangle too small; False for one that holds them, for one cell, and for a
        range this reader cannot read (the provider judges that one).
    """
    named = cells(a1_range)
    return named is not None and not named.holds(values)


__all__ = ["Cells", "cells", "column_letters", "column_number", "overflows", "width"]
