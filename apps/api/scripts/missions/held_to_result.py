"""What a message leaves out of the result it was written from, among what a person acts on.

A loop finds, a second model writes the message from its words. That rewriting may drop a
number out of caution: measured on 2026-12-25, a notification named a telephone number its
own message no longer gave (6 draws in 108 of the same request). It may drop a text too: an
invitation whose result held both answers was told with the accepting one alone. No wording
of the rules made it certain, so the message is read again here, without a model.

Three things only are held to the result, those a person dials, quotes, pays or sends and
cannot rebuild: a number of nine digits or more; an amount of money; a passage of twelve words
or more between quotation marks. Counting every figure marked one message in three (a code, a
page, a count left out on purpose), and passages of eight words took the titles of pages in:
nobody saw the one that mattered.

Pure functions; every repetition is bounded, so a long text costs what its length costs.
"""

from __future__ import annotations

import html
import re
from typing import Final

__all__ = ["loses_nothing", "numbers_left_out", "texts_left_out"]

#: What a number is compared on: its last digits, since a prefix may be left out.
_COMPARED_DIGITS: Final = 9
#: Beyond the longest telephone number, the digits are several numbers side by side.
_LONGEST_NUMBER: Final = 15

_TAG: Final = re.compile(r"<[^<>]{0,200}>")
_ADDRESS: Final = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
#: The number a link dials: a card may carry it there and nowhere else.
_DIALLED: Final = re.compile(r"\btel:([^\"'<>\s]{1,40})", re.IGNORECASE)
#: A date is never a number to dial, though its hour may follow it closely.
_DATE: Final = re.compile(r"(?<!\d)(?:\d{4}-\d\d-\d\d|\d{1,2}[/.]\d{1,2}[/.]\d{4})(?!\d)")

#: The digits of a number, in groups: what stands between two of them is no letter.
_NUMBER: Final = re.compile(
    r"(?<![\d.,])\+?\(?\d{1,15}(?:[ \u00a0\u202f\u2009.()/\-\u2011]{1,3}\d{2,8}){0,6}(?!\d)"
)
#: A figure as six languages write it: groups of three, or none, then at most two decimals.
_WRITTEN: Final = (
    r"(?<![\d.,])(?:\d{1,3}(?:[ \u00a0\u202f\u2009.,'’]\d{3}){1,4}(?!\d)|\d{1,15})"
    r"(?:[.,]\d{1,2}(?!\d))?"
)
_FIGURE: Final = re.compile(_WRITTEN)
#: What says that a figure is money: a sign (U+20A0 to U+20CF is the block of them), a code
#: that is no word of the six languages, or the name of a currency.
_CURRENCY: Final = (
    r"(?:(?:CA|US)?[$£¥\u20a0-\u20cf]"
    r"|\b(?:AUD|BRL|CAD|CHF|CNY|EUR|GBP|JPY|MXN|RMB|USD|euros?|dollars?|dólares|dollari)\b|元)"
)
_AMOUNT: Final = re.compile(rf"{_CURRENCY}\s?{_WRITTEN}|{_WRITTEN}\s?{_CURRENCY}", re.IGNORECASE)

#: Below, what stands between quotation marks is a title, a rule or a few words quoted.
_SHORTEST_TEXT: Final = 12
#: How many of its first words name a text.
_NAMED_WORDS: Final = 8
#: A passage between quotation marks, as six languages write them. It holds neither mark of its
#: pair, so a mark nobody closed is looked at once.
_QUOTED: Final = re.compile(
    r"«[^«»]{1,4000}»"
    r"|“[^“”„]{1,4000}”"
    r"|„[^“”„]{1,4000}[“”]"
    r'|"[^"]{1,4000}"'
    r"|「[^「」]{1,4000}」"
    r"|『[^『』]{1,4000}』"
)
#: A word, or an ideogram, which is one by itself.
_WORD: Final = re.compile(r"[\u3400-\u9fff]|[^\W_\u3400-\u9fff]+")


def _digits(written: str) -> str:
    return re.sub(r"\D", "", written)


def _value(figure: str) -> tuple[int, int]:
    """A figure as two whole numbers, whatever groups its digits."""
    decimals = re.search(r"[.,](\d{1,2})$", figure)
    whole = figure[: decimals.start()] if decimals else figure
    return int(_digits(whole)), int(decimals[1].ljust(2, "0")) if decimals else 0


def _words(text: str) -> str:
    """A text without its markup, nor the digits that are no number to act on."""
    return _DATE.sub(" ", _ADDRESS.sub(" ", _TAG.sub(" ", html.unescape(text))))


def numbers_left_out(result: str, message: str) -> list[str]:
    """The long numbers and the amounts of a result that a message written from it lacks.

    A message may leave one out on purpose: this says what to read, or to ask again, never
    that the message is wrong.

    Args:
        result: The words the message was written from.
        message: The message, markup included.

    Returns:
        Each as the result writes it, once, in its order.
    """
    said, kept = _words(result), _words(message)
    held = _digits(kept + " ".join(_DIALLED.findall(html.unescape(message))))
    paid = {_value(figure) for figure in _FIGURE.findall(kept)}
    lost: dict[object, tuple[int, str]] = {}
    for amount in _AMOUNT.finditer(said):
        figure = _FIGURE.search(amount[0])
        if figure and (value := _value(figure[0])) not in paid:
            lost.setdefault(value, (amount.start(), amount[0].strip()))
    # An amount is read once, as an amount.
    for number in _NUMBER.finditer(_AMOUNT.sub(lambda amount: "_" * len(amount[0]), said)):
        digits = _digits(number[0])
        if _COMPARED_DIGITS <= len(digits) <= _LONGEST_NUMBER:
            compared = digits[-_COMPARED_DIGITS:]
            if compared not in held:
                lost.setdefault(compared, (number.start(), number[0].strip()))
    return [written for _, written in sorted(lost.values())]


def _runs(text: str) -> list[tuple[str, str, str]]:
    """Each three words in a row, whatever lies between them."""
    words = [word.casefold() for word in _WORD.findall(text)]
    return list(zip(words, words[1:], words[2:], strict=False))


def texts_left_out(result: str, message: str) -> list[str]:
    """The texts between quotation marks of a result that a message written from it lacks.

    A text is there as long as half of its runs of three words are: neither its layout nor its
    punctuation counts, nor a word put for another.

    Args:
        result: The words the message was written from.
        message: The message, markup included.

    Returns:
        The first words of each, as the result writes them, once, in its order.
    """
    there = set(_runs(_words(message)))
    lost: dict[str, None] = {}
    for passage in _QUOTED.finditer(_words(result)):
        text = passage[0]
        words = list(_WORD.finditer(text))
        runs = _runs(text)
        if len(words) >= _SHORTEST_TEXT and 2 * sum(run in there for run in runs) < len(runs):
            lost.setdefault(text[words[0].start() : words[_NAMED_WORDS - 1].end()])
    return list(lost)


def _addresses(message: str) -> set[str]:
    return {found.rstrip(".,;:!?)»”") for found in _ADDRESS.findall(html.unescape(message))}


def loses_nothing(result: str, first: str, second: str) -> bool:
    """Whether a message written once more may replace the first one.

    Args:
        result: The words both were written from.
        first: The message that lacked something.
        second: The message written again.

    Returns:
        True when the second lacks no number, no amount and no text of the result, and no
        address the first one gave.
    """
    lacks = numbers_left_out(result, second) or texts_left_out(result, second)
    return not lacks and _addresses(first) <= _addresses(second)
