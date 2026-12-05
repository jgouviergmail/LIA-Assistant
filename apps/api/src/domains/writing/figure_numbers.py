"""Numbers as a person wrote them, read exactly: the oracle a chart's values are held to.

A chart drawn from a selection states figures. The model that reads the selection says what
each number IS (a label, a series, a unit); it never gets to supply one. Every value it
returns is therefore held to this module: the value must be a reading of a number the
selection actually holds, or the chart is refused.

A written number is ambiguous by itself — ``1,234`` is twelve hundred and thirty-four in
London and one and a quarter in Paris — and the document's language is not known. Every such
reading is therefore PLAUSIBLE, and the model, which reads the words around it, picks one.
What stays impossible is a figure no reading of the selection yields.

Two things are read, and they do not carry the same doubt:

- a table CELL stands apart from its neighbours: ``12 345`` or ``1,234,567`` in a cell is
  one figure, read as one;
- selected WORDS may be a sentence, a list or a row copied as text: there a space or a comma
  between digits may group one figure or separate two, and both readings stand (``12 345``
  is 12345, and 12 beside 345; ``2023,120`` is a decimal, and a year beside a value).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from decimal import Decimal, InvalidOperation
from typing import Final

#: What may stand between two digit groups: a space of any width, or an apostrophe.
#: Spelled by name: an invisible character in a source file is a defect waiting to happen.
_GROUP_SPACES: Final = (
    " \N{NO-BREAK SPACE}\N{NARROW NO-BREAK SPACE}\N{THIN SPACE}'\N{RIGHT SINGLE QUOTATION MARK}"
)
#: A minus as people type it and as a word processor rewrites it: the hyphen, the real minus
#: sign, and the dashes an automatic correction puts in its place.
_MINUS: Final = "-\N{MINUS SIGN}\N{EN DASH}\N{FIGURE DASH}\N{HYPHEN}\N{NON-BREAKING HYPHEN}"
#: A currency symbol may stand between a sign and its digits: ``-$1,234``.
_CURRENCY: Final = "$\N{EURO SIGN}\N{POUND SIGN}\N{YEN SIGN}"
#: What a dash FOLLOWS when it joins two things instead of opening a number: a Latin word, a
#: figure, a unit, a closing bracket or quote (``COVID-19``, ``2020-2021``, ``5%-10%``).
_JOINED: Final = r"A-Za-z\d_%)\]}!?.\"'*#&@^\+" + re.escape(_MINUS)
_SIGN: Final = rf"(?:(?<![{_JOINED}])(?P<sign>[+{re.escape(_MINUS)}])[{re.escape(_CURRENCY)}]?)?"
#: A figure glued after a Latin letter is a code (``A4``, ``v2``), not a number. Only Latin
#: letters: other scripts write a word and its figure without a space.
_START: Final = r"(?<![A-Za-z_\d])"
_MARKED: Final = r"(?:[.,]\d+)*"
#: One written number whose digit groups are spaced: ``1 234,5``.
_GROUPED_NUMBER: Final = re.compile(
    rf"{_SIGN}{_START}"
    rf"(?P<body>\d{{1,3}}(?:[{re.escape(_GROUP_SPACES)}]\d{{3}}(?!\d))+{_MARKED})"
)
#: One written number with no space inside: ``1234,5``, ``1.234,5``, ``.5``.
_PLAIN_NUMBER: Final = re.compile(rf"{_SIGN}{_START}(?P<body>\d+{_MARKED}|(?<![.,])\.\d+)")
_MARK: Final = re.compile(r"[.,]")
#: A value the model returns: digits, an optional decimal part, an optional minus.
_CANONICAL: Final = re.compile(r"^-?\d{1,15}(\.\d{1,6})?$")
#: The longest integer part a chart's scale can carry.
_MAX_INTEGER_DIGITS: Final = 15
#: Digits kept after the decimal mark, the table engine's own scale.
_MAX_DECIMALS: Final = 6
_GROUP_SPACE_TABLE: Final = {ord(character): None for character in _GROUP_SPACES}


def _decimal(digits: str, fraction: str = "") -> Decimal | None:
    """A number from its integer digits and its decimal digits, or None when out of range."""
    if not digits or len(digits) > _MAX_INTEGER_DIGITS or len(fraction) > _MAX_DECIMALS:
        return None
    try:
        return Decimal(f"{digits}.{fraction}" if fraction else digits)
    except InvalidOperation:
        return None


def _by_threes(runs: Sequence[str]) -> bool:
    """Whether digit runs spell ONE integer grouped by threes: 1 to 3 digits, then threes."""
    return 1 <= len(runs[0]) <= 3 and runs[0] != "0" and all(len(run) == 3 for run in runs[1:])


def _as_one_number(compact: str) -> list[Decimal]:
    """Every reading of a spelling as ONE number.

    Args:
        compact: Digits and their marks, group spaces removed.

    Returns:
        One reading; two when a single mark before three digits may group them or open a
        decimal part; none when the spelling cannot be one number (``12,15,18``).
    """
    runs, marks = _MARK.split(compact), _MARK.findall(compact)
    readings: list[Decimal | None]
    if not marks:
        readings = [_decimal(runs[0])]
    elif len(marks) == 1:
        readings = [_decimal(runs[0] or "0", runs[1])]
        if _by_threes(runs):
            readings.append(_decimal(runs[0] + runs[1]))
    elif len(set(marks)) == 1:
        # The same mark several times can only group digits, by threes.
        readings = [_decimal("".join(runs))] if _by_threes(runs) else []
    elif marks[-1] not in marks[:-1] and _by_threes(runs[:-1]):
        # Both marks: the last one written is the decimal mark, the other groups by threes.
        readings = [_decimal("".join(runs[:-1]), runs[-1])]
    else:
        readings = []
    return [value for value in readings if value is not None]


def _as_neighbours(compact: str) -> list[list[Decimal]]:
    """A spelling read as several numbers written without a space between them.

    A comma separates the items (``12,15,18``, ``2023,120``); an item that is no number
    itself is its digit runs (a date ``12.05.2024``, a version ``1.2.3``).

    Returns:
        The readings of each item, in the order written.
    """
    return [
        _as_one_number(item)
        or [number for run in item.split(".") if (number := _decimal(run)) is not None]
        for item in compact.split(",")
    ]


def _readings(body: str, *, cell: bool) -> tuple[list[Decimal], list[Decimal]]:
    """What a matched spelling may mean.

    Returns:
        The readings a sign written before the spelling applies to, then those it does not
        reach: the later items of a list.
    """
    compact = body.translate(_GROUP_SPACE_TABLE)
    whole = _as_one_number(compact)
    if cell and whole:
        # A cell holds ONE figure; only a spelling that cannot be one is read as several.
        return whole, []
    first, *others = _as_neighbours(compact)
    return [*whole, *first], [value for item in others for value in item]


def _signed(match: re.Match[str], text: str, *, cell: bool) -> Iterator[Decimal]:
    """A match's values with the sign it was written with; a doubtful sign both ways."""
    negative = (match.group("sign") or "+") in _MINUS
    before = text[match.start() - 1] if match.start() else " "
    bracketed = before == "(" and text[match.end() : match.end() + 1] == ")"
    # After a word of a script that writes no space, a dash may open a number or join two
    # things: both readings stand. A Latin word never comes before a sign (``_JOINED``).
    doubtful = negative and before.isalpha()
    signed, unsigned = _readings(match.group("body"), cell=cell)
    yield from unsigned
    for value in signed:
        yield -value if negative else value
        if bracketed:
            yield -value
        if doubtful:
            yield value


def written_numbers(text: str, *, cell: bool = False) -> frozenset[Decimal]:
    """Every number a text may state, under each plausible reading.

    A number in parentheses is read both ways: an accountant writes a loss ``(45)``, a
    sentence writes a count ``Paris (45)``. A figure glued after a Latin letter (``A4``,
    ``v2``) is a code, not a number.

    Args:
        text: Selected words, or the content of one table cell.
        cell: The text is ONE table cell: spaced or comma-joined digit groups are one
            figure there, never neighbouring numbers.

    Returns:
        The plausible values; a value's sign is part of it.
    """
    found: set[Decimal] = set()
    grouped = [(match.start("body"), match.end()) for match in _GROUPED_NUMBER.finditer(text)]
    for pattern in (_GROUPED_NUMBER, _PLAIN_NUMBER):
        for match in pattern.finditer(text):
            inside_a_group = pattern is _PLAIN_NUMBER and any(
                start <= match.start("body") < end for start, end in grouped
            )
            if cell and inside_a_group:
                continue
            found.update(_signed(match, text, cell=cell))
    return frozenset(found)


def canonical_number(value: str) -> Decimal | None:
    """A value the model returned, or None when it is not a plain number.

    Args:
        value: The model's spelling.

    Returns:
        The number when it is digits with an optional point and minus, else None.
    """
    spelled = value.strip()
    if not _CANONICAL.match(spelled):
        return None
    return Decimal(spelled)


__all__ = ["canonical_number", "written_numbers"]
