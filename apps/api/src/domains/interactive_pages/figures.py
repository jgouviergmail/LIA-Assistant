"""Numbers compared by their value: what a text shows of a figure, however it writes it.

A page parses a figure of its data to draw or to sort, and shows it back in its own way:
« 14,50 » becomes « 14.5 », « 1 234,56 » becomes « 1,234.56 ». Compared by their
characters, three figures a page did show were counted missing (measured 2026-12-23). So
a number is read as every value its writing may mean, and a figure is shown when one of
those values is among the values the page's text may mean:

- a decimal comma and a decimal point write the same number, and so do its leading and
  trailing zeros;
- digits grouped by three are one number, whatever groups them (a space, one of the spaces
  a line never breaks at, an apostrophe, a mark);
- three digits after one mark are a thousand in one language and a decimal in another:
  both are kept;
- a date, a ratio or a time is the numbers it is made of, whatever joins them.

The reading leans to the side of « shown »: a doubt never makes a figure missing, since a
miss asks the writer for a correction it could not make. No sign, no unit, no currency is
compared: only the number.
"""

from __future__ import annotations

import re
from typing import Final

#: What groups the digits of a number by three: a space, the spaces a line never breaks at
#: (no-break, narrow no-break, thin), an apostrophe. Written by their code points: typed,
#: they read as an ordinary space.
_GROUPING: Final = r"[ \u00a0\u202f\u2009'\u2019]"
#: A number touches no letter: ``1ER``, ``T1`` and ``3e`` are words.
_BEFORE: Final = r"(?<![^\W_])"
_AFTER: Final = r"(?![^\W_])"
#: A number as a text writes it: digits grouped by three with a decimal part at most, or
#: digits with decimal or grouping marks inside.
_FIGURE: Final = re.compile(
    rf"{_BEFORE}(?:(?P<grouped>\d{{1,3}}(?:{_GROUPING}\d{{3}})+(?:[.,]\d+)?)"
    rf"|(?P<marked>\d+(?:[.,]\d+)*)){_AFTER}"
)
_GROUPS: Final = re.compile(_GROUPING)
_MARKS: Final = re.compile(r"[.,]")
#: How many digits a group of a grouped number holds.
_GROUP_DIGITS: Final = 3


def _whole(digits: str) -> str:
    """A whole number as its value writes it: no leading zero."""
    return digits.lstrip("0") or "0"


def _decimal(whole: str, fraction: str) -> str:
    """A decimal number as its value writes it: no leading zero, no trailing one."""
    kept = fraction.rstrip("0")
    return f"{_whole(whole)}.{kept}" if kept else _whole(whole)


def _are_groups(parts: list[str]) -> bool:
    """Whether some runs of digits are one number grouped by three."""
    first, *others = parts
    return len(first) <= _GROUP_DIGITS and all(len(part) == _GROUP_DIGITS for part in others)


def _one_grouped(parts: list[str], marks: list[str]) -> str | None:
    """The one number several marks group, or None when they join several numbers."""
    if len(set(marks)) == 1:
        return _whole("".join(parts)) if _are_groups(parts) else None
    # Two kinds of mark at least: when those before the last are all one kind, the last is
    # another, and it is the decimal mark of one grouped number.
    grouping = marks[:-1]
    if len(set(grouping)) == 1 and _are_groups(parts[:-1]):
        return _decimal("".join(parts[:-1]), parts[-1])
    return None


def _marked(written: str) -> list[frozenset[str]]:
    """The numbers digits with marks inside stand for, each as the values it may mean."""
    parts, marks = _MARKS.split(written), _MARKS.findall(written)
    if not marks:
        return [frozenset({_whole(written)})]
    if len(marks) == 1:
        whole, fraction = parts
        readings = {_decimal(whole, fraction)}
        if len(fraction) == _GROUP_DIGITS:
            readings.add(_whole(whole + fraction))
        return [frozenset(readings)]
    grouped = _one_grouped(parts, marks)
    if grouped is not None:
        return [frozenset({grouped})]
    return [frozenset({_whole(part)}) for part in parts]


def figures_of(value: str) -> list[frozenset[str]]:
    """Every number a value writes, each as the values its writing may mean.

    Args:
        value: A value of the data, as its document writes it.

    Returns:
        One entry per number, in the value's order; a number is shown by a text when one
        of its readings is among :func:`figures_in` of that text. Empty for a value that
        writes no number.
    """
    asked: list[frozenset[str]] = []
    for found in _FIGURE.finditer(value):
        grouped = found["grouped"]
        asked.extend(_marked(found["marked"] if grouped is None else _GROUPS.sub("", grouped)))
    return asked


def figures_in(text: str) -> set[str]:
    """Every value the numbers of a text may mean.

    Digits a space groups may be one number or several: both are kept.

    Args:
        text: What a page shows.

    Returns:
        The readings of every number the text writes.
    """
    seen: set[str] = set()
    for found in _FIGURE.finditer(text):
        if found["grouped"] is None:
            written = [found["marked"]]
        else:
            written = [_GROUPS.sub("", found["grouped"]), *_GROUPS.split(found["grouped"])]
        for number in written:
            for readings in _marked(number):
                seen.update(readings)
    return seen
